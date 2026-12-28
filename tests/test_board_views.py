"""Overview navigation through the HTTP handler, with in-memory streams and synthetic cards."""
import html
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from email import message_from_bytes
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

from caimander import answers, board, config, i18n, server, waiting
from tests.test_board import agent, data, task, NOW


def question(cid, choose=True):
    options = [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]
    ask = {"kind": None, "options": options if choose else None,
           "text": None if choose else {"max": 20, "hint": ""}}
    return dict(task("Question " + cid, "waiting", cid), ask=ask)


class ViewsTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_lang, i18n.lang())
        i18n.set_lang("en")
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patch = mock.patch.dict(os.environ, HOME=home.name)
        patch.start()
        self.addCleanup(patch.stop)
        self.web = server.Board(config.parse({"local_no_token": True}), "t" * 43)
        self.clock = [0.0]
        self.web.tokens.clock = lambda: self.clock[0]
        self.tick = 2.0
        self.base = "/b/" + self.web.token + "/"
        self.snapshot = data(agent("dev", "acme", question("pick"), question("type", False), directory="/demo"),
                             agent("pm", "beta", task("At terminal", "waiting", "plain"),
                                   question("last"), directory="/demo"))
        self.web.collected = lambda: (self.snapshot, None)
        self.web.fresh = lambda: self.snapshot
        self.web.tell = lambda *_: True
        times = {waiting.key(a.machine, a.agent, item): NOW.timestamp() - seconds
                 for a in self.snapshot.agents for item, seconds in zip(a.tasks, (200, 100) if a.agent == "dev" else (300, 150))}
        saved = mock.patch.object(waiting, "read", return_value=times)
        saved.start()
        self.addCleanup(saved.stop)

    def request(self, path, headers="", body=""):
        if body:
            self.clock[0] += self.tick
        handler = server.Handler.__new__(server.Handler)
        handler.server = SimpleNamespace(board=self.web, server_port=9876)
        handler.client_address = ("127.0.0.1", 12345)
        raw = "%s %s HTTP/1.0\r\nHost: 127.0.0.1:9876\r\n%s\r\n%s" % (
            "POST" if body else "GET", path.split("#")[0], headers, body)
        handler.rfile, handler.wfile = io.BytesIO(raw.encode()), io.BytesIO()
        handler.handle()
        status, rest = handler.wfile.getvalue().split(b"\r\n", 1)
        head, html = rest.split(b"\r\n\r\n", 1)
        response = message_from_bytes(head)
        self.assertEqual("same-origin", response["Referrer-Policy"])
        self.assertEqual("same-origin", response["Cross-Origin-Resource-Policy"])   # every response, icons too
        return int(status.split()[1]), response, html.decode("utf-8", "replace")

    def test_cookie_and_closed_query(self):
        self.web.config = self.web.config._replace(board_view="one")
        cookie = "Cookie: board_view=list\r\n"
        for path in (self.base, "/"):
            status, head, page = self.request(path + "?open=acme&view=projects", cookie)
            self.assertEqual(200, status)
            self.assertIn('?view=projects" aria-current="page"', page)
            self.assertEqual("board_view=projects; Path=%s; Max-Age=31536000; HttpOnly; SameSite=Lax" % path,
                             head["Set-Cookie"])
            for suffix, sent, chosen in (("", cookie, "list"), ("?view=bogus", cookie, "list"),
                                         ("", "Cookie: board_view=bogus\r\n", "one")):
                status, head, page = self.request(path + suffix, sent)
                self.assertEqual(200, status)
                self.assertNotIn("bogus", page)
                self.assertIsNone(head["Set-Cookie"])
                self.assertIn('?view=%s" aria-current="page"' % chosen, page)
        for path in ("/b/wrong/?view=list", "/p/acme?view=one", "/?view=list&view=one",
                     "/?open=a&open=b", "/?view=list&x=1", "/?open=../", "/?view=list&", "/?"):
            status, head, _ = self.request(path, cookie)
            self.assertEqual(404, status, path)
            self.assertIsNone(head["Set-Cookie"])
        self.assertEqual(404, self.request("/?view=list", "Via: proxy\r\n")[0])
        with self.assertRaises(ValueError):
            config.parse({"board_view": "other"})

    def test_order_filter_remote_and_tokens(self):
        page = self.request("/?view=list")[2]
        self.assertEqual(["beta-plain", "acme-pick", "beta-last", "acme-type"], re.findall(r'id="ak-([^"]+)"', page))
        for method, ids in (("choose", ["acme-pick", "beta-last"]), ("write", ["acme-type"]), ("terminal", ["beta-plain"])):
            before = len(self.web.tokens.live)
            status, head, page = self.request("/?open=list:" + method)
            self.assertEqual(200, status)
            self.assertIsNone(head["Set-Cookie"])
            self.assertEqual(ids, re.findall(r'id="ak-([^"]+)"', page))
            self.assertEqual(before + int(method != "terminal"), len(self.web.tokens.live))
        before = len(self.web.tokens.live)
        for view in config.BOARD_VIEWS:
            page = self.request(self.base + "?view=" + view, "Via: proxy\r\n")[2]
            self.assertIn("<li>Yes</li>", page)
            self.assertIn(board.t("ask.remote", who="dev"), page)
            self.assertNotIn("<form", page)
        self.assertEqual(before, len(self.web.tokens.live))

    def press(self, page, **fields):
        """Post the first form of a page, as its button or box would."""
        form = dict(re.findall('name="(t|card|agent|page|q)" value="([^"]*)"', page.split("</form>")[0]))
        body = urlencode(dict(form, **fields))
        headers = ("Origin: http://127.0.0.1:9876\r\nContent-Type: application/x-www-form-urlencoded\r\n"
                   "Content-Length: %d\r\n" % len(body))
        return form["card"], self.request("/answer", headers, body)

    def test_a_tap_under_a_second_after_the_page_is_not_filed(self):
        told = []
        self.web.tell = lambda record, path: not told.append(record)
        for path in ("/?view=one", "/?view=list", "/?view=projects&open=acme", "/p/acme"):
            page = self.request(path)[2]
            self.tick, made = 0.0, self.clock[0]
            for age in (0.06, 0.3, 0.99):
                self.clock[0] = made + age
                card, (status, head, again) = self.press(page, option="yes")
                self.assertEqual(400, status, (path, age))
                self.assertIn(board.t("ask.early"), again)
                self.assertIn('id="ak-%s%s"' % ("" if path == "/p/acme" else "acme-", card), again)
            self.assertEqual([], told, path)
            self.assertIsNone(answers.read("dev", card), path)
            if path == "/?view=one":
                self.assertIn("Question 1 of 4", again)
            # the page that came back holds for a second too, then one press is enough
            self.assertEqual(400, self.press(again, option="yes")[1][0])
            self.clock[0] += 1.0
            self.assertEqual(303, self.press(again, option="yes")[1][0], path)
            self.assertEqual(card, told.pop()["card"])
            os.remove(os.path.expanduser("%s/dev/%s.json" % (answers.DIR, card)))

    def test_typed_words_survive_a_fast_press(self):
        self.tick = 0.0
        page = self.request("/?open=list:write")[2]
        _, (status, _, again) = self.press(page, text="keep these words")
        self.assertEqual(400, status)
        self.assertIn(">keep these words</textarea>", again)
        self.assertIsNone(answers.read("dev", "type"))
        page = self.request("/p/acme")[2]
        form = page[page.index('<details class="ak-y"'):]
        _, (status, _, again) = self.press(form, option="other", text="my own words")
        self.assertIn('<details class="ak-y" open>', again)
        self.assertIn(">my own words</textarea>", again)

    def test_a_second_post_of_a_token_says_it_may_be_in_and_links_to_the_card(self):
        for path, link in (("/?open=acme", "/?open=acme#ak-acme-pick"), ("/p/acme", "/p/acme#ak-pick")):
            page = self.request(path)[2]
            self.assertEqual(303, self.press(page, option="yes")[1][0])
            _, (status, _, again) = self.press(page, option="yes")
            self.assertEqual(403, status)
            self.assertIn(board.t("ask.used_h"), again)
            self.assertIn('href="%s"' % link, again)
            os.remove(os.path.expanduser("%s/dev/pick.json" % answers.DIR))
        self.web.tokens.used.clear()
        status, _, again = self.press(page, option="yes")[1]
        self.assertEqual(403, status)
        self.assertIn(board.t("ask.403_h"), again)

    def back_of(self, page):
        return html.unescape(re.search('<section class="akp".*?<a href="([^"]+)"', page)[1])

    def test_a_refusal_goes_back_to_the_arrangement_it_came_from(self):
        for query, back in (("?open=list:choose", "/?open=list:choose"), ("?view=one", "/")):
            page = self.request("/" + query)[2]
            card = self.press(page, option="yes")[0]
            os.remove(os.path.expanduser("%s/dev/%s.json" % (answers.DIR, card)) if card != "last"
                      else os.path.expanduser("%s/pm/%s.json" % (answers.DIR, card)))
            # sent twice: still the same arrangement, on that card
            again = self.press(page, option="yes")[1][2]
            link = self.back_of(again)
            self.assertIn("?open=%s:" % ("one" if back == "/" else "list"), link)
            self.assertIn(link.split("#")[1], self.request(link)[2])
            page = self.request("/" + query)[2]
            self.web.tokens.used.clear()
            self.web.tokens.live.clear()
            self.web.data = self.snapshot   # the last read, which an expired form names its project from
            form = dict(re.findall('name="(t|card|agent|page|q)" value="([^"]*)"', page.split("</form>")[0]))
            body = urlencode(dict(form, option="yes"))
            headers = ("Origin: http://127.0.0.1:9876\r\nContent-Type: application/x-www-form-urlencoded\r\n"
                       "Cookie: board_view=%s\r\nContent-Length: %d\r\n" % ("one" if back == "/" else "list", len(body)))
            status, _, expired = self.request("/answer", headers, body)
            self.assertEqual(403, status)
            self.assertEqual("/" if back == "/" else "/?open=list:all", self.back_of(expired))
        page = self.request("/?open=list:choose")[2]
        self.snapshot = data(agent("dev", "acme", directory="/demo"))
        status, _, gone = self.press(page, option="yes")[1]
        self.assertEqual((410, "/?open=list:choose"), (status, self.back_of(gone)))

    def test_one_question_opens_what_the_header_points_at(self):
        page = self.request("/?view=one")[2]
        self.assertIn('<details class="panel" id="health">', page)
        self.assertIn('<details class="panel" id="usage">', page)
        self.snapshot = self.snapshot._replace(problems=("missing",))
        self.web.config = self.web.config._replace(budgets={"acme": 100})
        self.web.collected = lambda: (self.snapshot, board.Usage(0, 0, 110, {"acme": 110}))
        page = self.request("/?view=one")[2]
        self.assertIn('<details class="panel" id="health" open>', page)
        self.assertIn('<details class="panel" id="usage" open>', page)
        self.assertIn('<details class="panel" id="projects">', page)

    def test_title_and_icons(self):
        for lang, title in (("en", "caimander board"), ("zh-Hant", "caimander 看板")):
            i18n.set_lang(lang)
            for path, shown in (("/", title), ("/p/acme", "acme" + i18n.t("sep.dot") + title), (self.base, title)):
                page = self.request(path)[2]
                self.assertIn("<title>%s</title>" % shown, page)
                self.assertIn('<link rel="icon" href="/icon.svg" type="image/svg+xml">', page)
                self.assertIn('<link rel="apple-touch-icon" href="/apple-touch-icon.png">', page)
                self.assertIn('<meta name="apple-mobile-web-app-title" content="%s">' % title, page)
            self.assertIn("%s%s</title>" % (i18n.t("sep.dot"), title), board.refusal_page(410, "acme", "/"))
            export = board.render_board(self.snapshot, {})
            self.assertIn("<title>%s</title>" % title, export)
            self.assertNotIn("<link", export)
        for path, kind in (("/icon.svg", "image/svg+xml"), ("/apple-touch-icon.png", "image/png")):
            answers_of = []
            for source, hosts in (("127.0.0.1", ["127.0.0.1:9876"]), ("192.0.2.1", ["elsewhere.example"])):
                for _ in range(40):   # more than the wrong guesses allowed in a minute
                    status, body = self.web.route(path, source, hosts, 9876)
                self.assertEqual((200, kind), (status, body[0]))
                answers_of.append(body)
            self.assertEqual(answers_of[0], answers_of[1])
            for cookie in ("", "Cookie: board_view=one\r\n"):
                status, head, _ = self.request(path, cookie)
                self.assertEqual((200, "nosniff", None), (status, head["X-Content-Type-Options"], head["Set-Cookie"]))
                self.assertIn("img-src 'self'", head["Content-Security-Policy"])
                self.assertIn("default-src 'none'", head["Content-Security-Policy"])
            for bad in (path + "?x=1", path + "?", "/x/.." + path, path.replace(".", "%2e"), path + "/", "/b/wrong" + path,
                        "/" + path, path.upper()):
                self.assertEqual(404, self.web.route(bad, "127.0.0.1", ["127.0.0.1:9876"], 9876)[0], bad)
        self.assertTrue(server.ICONS["/apple-touch-icon.png"][1].startswith(b"\x89PNG"))

    def test_fifty_cards_and_skip_reload(self):
        self.snapshot = data(agent("dev", "acme", *(question("q%d" % i) for i in range(50)), directory="/demo"))
        for view in config.BOARD_VIEWS:
            page = self.request("/?view=" + view)[2]
            self.assertIn("Needs you</span><b>50</b>", page)
            self.assertIn('id="projects"', page)
            self.assertIn('id="usage"', page)
            self.assertNotIn("<script", page)
            self.assertNotIn(" style=", page)
            self.assertEqual(1 if view == "one" else 50, page.count('id="ak-'))
            if view == "one":
                self.assertEqual(49, page.split('<details class="rest">')[1].split('</details>')[0].count("<li>"))
            export = board.render_board(self.snapshot, {}, view=view)
            self.assertEqual(50, export.count('id="ak-'))
            self.assertNotIn("<form", export)
        self.assertEqual(3, len(self.web.tokens.live))
        seen = []
        for i in range(50):
            self.assertIn("Question %d of 50" % (i + 1), page)
            seen.append(re.search('id="ak-acme-(q[0-9]+)" open', page)[1])
            link = re.search('href="([^"]+)">Skip</a>', page)[1]
            page = self.request(link)[2]
            if i == 0:
                self.assertIn('id="ak-acme-q0" open', self.request(link)[2])
        self.assertEqual(["q%d" % i for i in range(50)], seen)
        self.assertIn('id="ak-acme-q0" open', page)

    def test_post_returns_without_setting_or_trusting_a_cookie(self):
        for path, view, cid, following in (("/?open=list:choose", "list", "pick", "beta-last"),
                                            ("/?view=one", "one", "last", "acme-type")):
            page = self.request(path)[2]
            fields = dict(re.findall('name="(t|card|agent|page|q)" value="([^"]*)"', page.split("</form>")[0]))
            self.assertEqual(cid, fields["card"])
            body = urlencode(dict(fields, option="yes"))
            headers = ("Origin: http://127.0.0.1:9876\r\nContent-Type: application/x-www-form-urlencoded\r\n"
                       "Cookie: board_view=projects\r\nContent-Length: %d\r\n" % len(body))
            status, head, _ = self.request("/answer", headers, body)
            self.assertEqual(303, status)
            self.assertIsNone(head["Set-Cookie"])
            self.assertTrue(head["Location"].endswith("#ak-" + following))
            status, head, page = self.request(head["Location"])
            self.assertIsNone(head["Set-Cookie"])
            self.assertIn('?view=%s" aria-current="page"' % view, page)
            self.assertIn('id="ak-%s" open' % following, page)

    def test_skip_then_answer_keeps_the_next_question_and_error_context(self):
        page = self.request("/?view=one")[2]
        page = self.request(re.search('href="([^"]+)">Skip</a>', page)[1])[2]
        for option, expected in (("missing", 400), ("yes", 303)):
            fields = dict(re.findall('name="(t|card|agent|page|q)" value="([^"]*)"', page.split("</form>")[0]))
            self.assertEqual("last", fields["card"])
            body = urlencode(dict(fields, option=option))
            headers = ("Origin: http://127.0.0.1:9876\r\nContent-Type: application/x-www-form-urlencoded\r\n"
                       "Content-Length: %d\r\n" % len(body))
            status, head, page = self.request("/answer", headers, body)
            self.assertEqual(expected, status)
            if status == 400:
                self.assertIn("Question 2 of 4", page)
        page = self.request(head["Location"])[2]
        self.assertIn("Question 2 of 3", page)
        self.assertIn('id="ak-acme-type" open', page)
        self.assertIn('<details class="receipts">', page)

    def phone_cards(self):
        i18n.set_lang("zh-Hant")
        cards = [question("item%d" % i) for i in range(46)]
        for row in cards:
            row["title"] = "請選擇這次要使用的部署方式與時間"
            row["desc"] = "請先確認測試環境的結果，再選擇下一步。"
            row["ask"]["options"] += [{"id": "soon", "label": "明天再決定"}, {"id": "later", "label": "下週部署"}]
        self.snapshot = data(agent("demo-dev", "acme", *cards, directory="/demo"))

    def test_one_question_before_preview_and_closed_sections(self):
        self.phone_cards()
        for prefix, headers in (("/", ""), (self.base, "Via: proxy\r\n")):
            page = self.request(prefix + "?view=one", headers)[2].split("<body>")[1]
            first, rest = page.split('<details class="rest"><summary>其餘 45 題</summary>')
            self.assertIn("第 1 題，共 46 題", first)
            self.assertIn('id="ak-acme-item0" open', first)
            self.assertLess(first.index("下週部署"), first.index("略過"))
            self.assertIn("下一題 · acme · 請選擇", first)
            self.assertEqual(["projects", "health", "usage"], re.findall('<details class="panel" id="(.*?)">', rest))
            self.assertNotIn("<form", rest)
            if headers:
                self.assertIn("<li>下週部署</li>", first)
                self.assertNotIn("<form", first)
            else:
                self.assertEqual(4, first.count('button type="submit" name="option"'))
            link = re.findall('href="([^"]+)"', rest.split("</details>")[0])[2]
            self.assertIn("第 4 題，共 46 題", self.request(link, headers)[2])
            self.assertIn("第 1 題，共 46 題", self.request(link, headers)[2])

    def test_a_question_of_another_machine_says_its_kind_but_comes_after_those_answered_here(self):
        self.snapshot = data(agent("far", "acme", question("away")), agent("dev", "beta", question("near"), directory="/demo"))
        with mock.patch.object(waiting, "read", return_value={}):
            _, _, listed = self.request("/?view=list")
            _, _, one = self.request("/?view=one")
        self.assertEqual(2, listed.count('<span class="method">Choose</span>'))
        self.assertLess(one.index("beta"), one.index("acme"))

    def test_list_has_short_agent_and_method_with_full_owner_inside(self):
        self.phone_cards()
        page = self.request(self.base + "?view=list", "Via: proxy\r\n")[2]
        rows = re.findall(r'<details class="cd"[^>]*><summary>(.*?)</summary>', page)
        self.assertEqual(46, len(rows))
        for row in rows:
            self.assertTrue(row.startswith('<span><span class="source">acme</span>'))
            self.assertIn('<small>demo-dev</small></span><span class="method">選擇</span>', row)
            self.assertNotIn("@", row)
        self.assertIn("<dd>demo-dev @ laptop</dd>", page)

    @unittest.skipUnless(os.environ.get("QA_BROWSER"), "set QA_BROWSER to a headless Chromium binary")
    def test_phone_viewport(self):
        self.phone_cards()
        self.snapshot = self.snapshot._replace(problems=("missing",))
        self.snapshot.agents[0].tasks[0]["ask"]["kind"] = "spend"
        self.web.config = self.web.config._replace(budgets={"acme": 100})
        self.web.collected = lambda: (self.snapshot, board.Usage(0, 0, 110, {"acme": 110}))
        # Measure the unchanged board in a test-only frame, with no scripts in the board itself.
        for view, remote in (("list", True), ("one", False), ("one", True)):
            page = self.request(self.base + "?view=" + view, "Via: proxy\r\n" if remote else "")[2]
            self.assertIn(board.t("board.incomplete"), page.split("</header>")[0])
            self.assertIn(board.t("board.over"), page.split("</header>")[0])
            fixture = """<iframe width="390" height="844" srcdoc="%s"></iframe>
            <script>onload = () => {
              const d = document.querySelector('iframe').contentDocument;
              const box = s => d.querySelector(s).getBoundingClientRect();
              const result = {width:d.documentElement.scrollWidth,
                bottom:box(d.querySelector('.list') ?
                  '.cards > li:nth-child(9)' : '.next').bottom};
              if (d.querySelector('.list')) {
                result.agent = box('.cd small').top;
                result.method = box('.cd .method').top;
              } else {
                result.preview = box('.next span').height;
                result.options = Array.from(d.querySelectorAll('.ak-o button,.ak li'),
                  e => e.getBoundingClientRect().bottom);
              }
              document.body.textContent = JSON.stringify(result);
            }</script>""" % html.escape(page)
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "viewport.html")
                with open(path, "w", encoding="utf-8") as f:
                    f.write('<meta charset="utf-8">' + fixture)
                output = subprocess.check_output([
                    os.environ["QA_BROWSER"], "--headless", "--no-sandbox", "--disable-gpu",
                    "--single-process", "--no-zygote", "--disable-background-networking",
                    "--hide-scrollbars", "--dump-dom", "file://" + path], stderr=subprocess.PIPE, timeout=30)
            sizes = json.loads(output.decode().split("<body>")[1].split("</body>")[0])
            self.assertEqual(390, sizes["width"])
            self.assertLessEqual(sizes["bottom"], 844, sizes)
            if view == "list":
                self.assertAlmostEqual(sizes["agent"], sizes["method"], delta=1)
            else:
                self.assertTrue(0 < sizes["preview"] < 32)
                self.assertEqual(4, len(sizes["options"]))
                self.assertTrue(all(0 < y < sizes["bottom"] for y in sizes["options"]))
