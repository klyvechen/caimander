"""board-ask (SPEC 3.1, 13.1): answering a waiting card on the board. A real server on a free port, a fake herdr."""
import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from urllib.parse import urlencode

from caimander import answers, board, config, i18n, server, spec

NOW = datetime.now(timezone.utc)


def card(cid, title, ask=None, status="waiting"):
    out = {"id": cid, "title": title, "status": status}
    if ask is not None:
        out["ask"] = ask
    return out


OPTIONS = {"options": [{"id": "teal", "label": "Teal"}, {"id": "white", "label": "White"}]}
CARDS = [
    card("pick", "Which colour?", OPTIONS),
    card("pay", "Upgrade the runner?", dict(OPTIONS, kind="spend")),
    card("say", "What should the note say?", {"text": {"max": 20, "hint": "one short line"}}),
    card("plain", "Plain waiting card"),
    card("busy", "A doing card with an ask", OPTIONS, status="doing"),
]


class AskTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")
        self.addCleanup(i18n.set_lang, "en")
        soon = mock.patch.object(answers, "MIN_AGE", 0)   # the double tap has its own tests (test_board_views)
        soon.start()
        self.addCleanup(soon.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = mock.patch.dict(os.environ, HOME=self.tmp.name)
        home.start()
        self.addCleanup(home.stop)
        self.status = os.path.join(self.tmp.name, "status")
        os.makedirs(self.status)
        self.write_status(CARDS)
        self.token = server.load_token(os.path.join(self.tmp.name, "token"))
        self.server = server.make_server(config.Config("laptop", (self.status,), {}, False), self.token, 0)
        self.told = []
        self.delivered = True

        def tell(record, path):
            self.told.append((record, path, answers.message(record, path)))
            if not self.delivered:
                answers.tell(record, path, run=lambda *a, **k: mock.Mock(returncode=1))
            return self.delivered
        self.server.board.tell = tell
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port
        self.base = "/b/%s/" % self.token
        self.root = os.path.join(self.tmp.name, ".local", "state", "caimander", "answers")

    def write_status(self, cards):
        with open(os.path.join(self.status, "demo-dev.json"), "w") as f:
            json.dump({"csf": 0, "agent": "demo-dev", "project": "acme", "updated": datetime.now(timezone.utc).isoformat(),
                       "tasks": cards}, f)
        board_ = getattr(self, "server", None)
        if board_:
            board_.board.data = None

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        text = response.read().decode()
        self.assertEqual("same-origin", response.getheader("Referrer-Policy"), response.status)
        out = (response.status, text, response)
        conn.close()
        return out

    def page(self, path=None):
        status, text, _ = self.request("GET", path or self.base)
        self.assertEqual(200, status)
        return text

    def token_of(self, page):
        return re.search(r'name="t" value="([^"]+)"', page).group(1)

    def post(self, fields, page=None, **headers):
        """A form post as the page itself would send it; headers override the right ones."""
        page = page or self.page()
        form = re.search(r'name="t" value="[^"]+"><input type="hidden" name="card" value="%s"><input type="hidden" name="agent" value="[^"]*">'
                         r'<input type="hidden" name="page" value="([^"]*)"><input type="hidden" name="q" value="(\w+)">' % fields["card"], page)
        found = form.groups() if form else ("", "0" * 16)           # a card the page has no form for: a made-up q
        body = urlencode(dict({"t": self.token_of(page), "agent": "demo-dev", "page": found[0], "q": found[1]}, **fields))
        sent = {"Content-Type": "application/x-www-form-urlencoded", "Origin": "http://127.0.0.1:%d" % self.port}
        sent.update(headers)
        sent = {k: v for k, v in sent.items() if v is not None}
        return self.request("POST", self.base + "answer", body, sent)

    def answer_file(self, card_id="pick"):
        return os.path.join(self.root, "demo-dev", card_id + ".json")

    # ---- what the page shows
    def test_an_answer_written_from_the_simplified_board_is_the_same_bytes(self):
        written = []
        for lang in ("zh-Hant", "zh-Hans"):
            i18n.set_lang(lang)                      # setUp's cleanup sets "en" again
            self.assertIn('<html lang="%s">' % lang, self.page())
            status, _, _ = self.post({"card": "say", "text": "這個專案的檔案"})
            self.assertEqual(303, status)
            with open(self.answer_file("say"), "rb") as f:
                written.append(re.sub(rb'"at": "[^"]*"', b"", f.read()))          # only the time may differ
            os.remove(self.answer_file("say"))
        self.assertEqual(written[0], written[1])
        self.assertIn("這個專案的檔案".encode("utf-8"), written[0])

    def test_the_forms_the_counts_and_the_policy(self):
        text = self.page()
        self.assertIn('<button type="submit" name="option" value="teal">Teal</button>', text)
        self.assertIn("Other (type it)", text)
        self.assertIn('action="%sanswer"' % self.base, text)
        self.assertIn("Second yes", text)                                       # only the one with a kind
        self.assertEqual(1, text.count("Second yes"))
        self.assertIn('maxlength="20"', text)                                    # the text card's limit
        self.assertIn("one short line", text)
        self.assertNotIn("Reply to demo-dev", text.split("Plain waiting card")[0].split("Which colour?")[1])
        self.assertNotIn('value="busy"', text)                                   # only a waiting card reads its ask
        self.assertIn('<div class="disp"><span>Needs you</span><b>4</b>', text)
        _, _, response = self.request("GET", self.base)
        self.assertIn("form-action 'self'", response.getheader("Content-Security-Policy"))
        project = self.page(self.base + "p/acme")
        self.assertIn("Your call 4", project)
        self.assertIn('id="ak-say"', project)                                    # the project page: the plain card id
        self.assertIn('id="ak-acme-say"', text)                                  # the overview: with the project

    def test_form_policy_preserves_the_local_origin(self):
        for path in (self.base, self.base + "p/acme"):
            _, page, response = self.request("GET", path)
            # A browser sends Origin: null for a form served with no-referrer.
            self.assertEqual("same-origin", response.getheader("Referrer-Policy"))
            fields = {"card": "say", "text": ""}
            self.assertEqual(403, self.post(fields, page=page, Origin="null")[0])
            status, retry, response = self.post(fields, page=page)
            self.assertEqual(400, status)
            self.assertEqual("same-origin", response.getheader("Referrer-Policy"))
            self.assertEqual(303, self.post({"card": "say", "text": "ok"}, page=retry)[0])
            os.unlink(self.answer_file("say"))

    def test_read_only_receipts_hide_free_text(self):
        self.post({"card": "pick", "option": "other", "text": "private words"})
        self.post({"card": "pay", "option": "teal"})
        self.post({"card": "say", "text": "private reply"})
        for path in (self.base, self.base + "p/acme"):
            _, text, _ = self.request("GET", path, headers={"Via": "proxy"})
            self.assertEqual(2, text.count("Answered with text"))
            self.assertIn("You chose <q>Teal</q>", text)
            for words in ("private words", "private reply"):
                self.assertNotIn(words, text)
                self.assertIn(words, self.page(path))

    def test_expired_form_returns_to_open_project(self):
        for path in (self.base, self.base + "p/acme"):
            page = self.page(path)
            self.server.board.tokens.live.clear()
            status, html, _ = self.post({"card": "say", "text": "test"}, page=page)
            self.assertEqual(403, status)
            self.assertIn('href="%s?open=acme#project-acme"' % self.base, html)

    def test_a_static_page_without_a_server_shows_no_form(self):
        from caimander import collect
        from caimander.sources.base import AgentSnapshot
        parsed = spec.parse(json.dumps({"csf": 0, "agent": "demo-dev", "project": "acme", "updated": NOW.isoformat(),
                                        "tasks": CARDS}).encode(), "demo-dev", NOW).data
        view = collect.Collected([AgentSnapshot("laptop", "demo-dev", "acme", "working", parsed["tasks"], NOW, directory="/x")], (), 1, NOW)
        self.assertNotIn("<form", board.render_board(view, {}, None, base=None))

    # ---- answering
    def test_one_click_files_the_answer_tells_the_agent_and_the_card_reads_answered(self):
        status, _, response = self.post({"card": "pick", "option": "teal"})
        self.assertEqual(303, status)
        self.assertEqual(self.base + "?open=acme#ak-acme-pay", response.getheader("Location"))
        returned = self.page(response.getheader("Location").split("#")[0])
        self.assertIn('<details class="row project" open>', returned)
        self.assertIn('<details class="cd" id="ak-acme-pay" open>', returned)
        self.assertIn('id="ak-acme-pick"', returned)
        record = json.load(open(self.answer_file()))
        self.assertEqual(("pick", "teal", "board"), (record["card"], record["option"], record["via"]))
        self.assertEqual((0o600, 0o700), (os.stat(self.answer_file()).st_mode & 0o777,
                                           os.stat(os.path.dirname(self.answer_file())).st_mode & 0o777))
        self.assertEqual("〔caimander 看板・使用者回答〕 card=pick option=teal", self.told[0][2])
        text = self.page()
        self.assertIn("You chose <q>Teal</q>", text)
        self.assertIn("Answered; demo-dev is on it", text)
        self.assertIn("<b>3</b>", text.split("Needs you</span>")[1])             # 4 -> 3: an answered card no longer calls

    def test_the_second_answer_is_refused_and_the_first_stays(self):
        second = self.page(self.base + "p/acme")                                   # a page read before the first answer
        self.post({"card": "pick", "option": "teal"})
        before = open(self.answer_file()).read()
        status, text, _ = self.post({"card": "pick", "option": "white"}, page=second)
        self.assertEqual(409, status)
        self.assertIn('href="%s?open=acme#project-acme"' % self.base, text)
        self.assertIn("already answered", text)
        self.assertIn("Teal", text)
        self.assertEqual(before, open(self.answer_file()).read())
        self.assertEqual(1, len(self.told))

    def test_a_typed_answer_goes_in_the_file_and_the_message_names_the_file_not_the_text(self):
        self.assertEqual(303, self.post({"card": "say", "text": "Ship\r\nit \x07now"}, page=self.page(self.base + "p/acme"))[0])
        record = json.load(open(self.answer_file("say")))
        self.assertEqual("Ship it now", record["text"])                          # breaks became spaces, controls went
        message = self.told[-1][2]
        self.assertIn("text-file=" + self.answer_file("say"), message)
        self.assertNotIn("Ship", message)

    def test_other_files_option_other_with_the_text(self):
        status, _, response = self.post({"card": "pick", "option": "other", "text": "Something warmer"},
                                        page=self.page(self.base + "p/acme"))
        self.assertEqual((303, self.base + "p/acme#ak-pay"), (status, response.getheader("Location")))
        returned = self.page(response.getheader("Location").split("#")[0])
        self.assertIn('<details class="cd" id="ak-pay" open>', returned)
        self.assertIn('id="ak-pick"', returned)
        record = json.load(open(self.answer_file()))
        self.assertEqual(("other", "Something warmer"), (record["option"], record["text"]))
        self.assertIn("option=other text-file=", self.told[0][2])
        self.assertIn("You wrote <q>Something warmer</q>", self.page(self.base + "p/acme"))

    def test_a_kind_card_says_the_agent_will_ask_again_once_answered(self):
        self.post({"card": "pay", "option": "teal"})
        self.assertIn("will still ask you once more", self.page())

    def test_an_answer_not_delivered_shows_the_line_to_paste_and_stays(self):
        self.delivered = False
        status, _, response = self.post({"card": "pick", "option": "teal"})
        location = self.base + "?open=acme#ak-acme-pick"
        self.assertEqual((303, location), (status, response.getheader("Location")))
        returned = self.page(location.split("#")[0])
        self.assertIn('<details class="row project" open>', returned)
        self.assertIn('id="ak-acme-pick" open>', returned)
        self.assertIn('class="ak-x"', returned)
        _, _, response = self.post({"card": "say", "text": "ok"}, page=self.page(self.base + "p/acme"))
        self.assertEqual(self.base + "p/acme#ak-say", response.getheader("Location"))
        self.assertIn('id="ak-say" open>', self.page(self.base + "p/acme"))
        reload = self.page()
        self.assertIn('href="#health">Needs a look 2</a>', reload.split("</header>")[0])
        self.assertIn('href="%s"' % location, reload.split('id="health"')[1])
        text = self.page()
        self.assertIn("Saved, not delivered", text)
        self.assertIn("[caimander board: user answer] card=pick", text)
        self.assertNotIn(self.root, text)                                         # no path on the page
        self.assertTrue(os.path.exists(self.answer_file()[:-5] + ".untold"))

    # ---- who may post
    def test_forged_requests_are_refused_and_write_nothing(self):
        page = self.page()
        good = {"card": "pick", "option": "teal"}
        cases = {
            "other host": dict(Host="evil.example:%d" % self.port),
            "host without port": dict(Host="127.0.0.1"),
            "no origin": dict(Origin=None),
            "other origin": dict(Origin="http://evil.example"),
            "origin of another port": dict(Origin="http://127.0.0.1:1"),
            "origin null": dict(Origin="null"),
            "json": {"Content-Type": "application/json"},
            "multipart": {"Content-Type": "multipart/form-data; boundary=x"},
            "type with charset": {"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
        }
        for name, headers in cases.items():
            status, text, _ = self.post(good, page=page, **headers)
            self.assertEqual(403, status, name)
            self.assertNotIn("Host", text)                                        # it does not say which rule it broke
        for name, fields in {"bad token": {"t": "nope"}, "no token": {"t": ""}, "extra field": {"x": "1"}}.items():
            self.assertEqual(403, self.post(dict(good, **fields), page=page)[0], name)
        self.assertEqual(403, self.request("POST", self.base + "answer", "t=%s&card=pick" % ("a" * 5000),
                                           {"Content-Type": "application/x-www-form-urlencoded",
                                            "Origin": "http://127.0.0.1:%d" % self.port})[0])
        self.assertEqual(403, self.request("POST", self.base + "answer", "",
                                           {"Content-Type": "application/x-www-form-urlencoded",
                                            "Origin": "http://127.0.0.1:%d" % self.port})[0])
        self.assertFalse(os.path.exists(self.root))
        self.assertEqual([], self.told)
        self.assertEqual(303, self.post(good, page=page)[0])                          # and the right one still works

    def test_a_token_serves_one_answer_and_not_a_second_post(self):
        page = self.page()
        self.assertEqual(303, self.post({"card": "pick", "option": "teal"}, page=page)[0])
        self.assertEqual(403, self.post({"card": "say", "text": "hello"}, page=page)[0])        # the same page's token again
        self.assertFalse(os.path.exists(self.answer_file("say")))

    def test_tokens_expire_and_a_restart_forgets_them(self):
        clock = [0.0]
        tokens = answers.Tokens(clock=lambda: clock[0])
        old, fresh = tokens.make(), tokens.make()
        clock[0] += answers.TOKEN_LIFE + 1
        self.assertEqual("unknown", tokens.take(old)[0])
        self.assertEqual("unknown", tokens.take(fresh)[0])
        real = mock.patch.object(answers, "MIN_AGE", 1.0)
        real.start()
        self.addCleanup(real.stop)
        young = tokens.make()
        self.assertEqual("early", tokens.take(young)[0])
        clock[0] += answers.MIN_AGE
        self.assertEqual(["ok", "used"], [tokens.take(young)[0] for _ in range(2)])
        for _ in range(answers.MAX_TOKENS + 20):
            spent = tokens.make()
            clock[0] += answers.MIN_AGE
            tokens.take(spent)
        self.assertEqual(answers.MAX_TOKENS, len(tokens.used))
        for _ in range(answers.MAX_TOKENS + 20):
            tokens.make()
        self.assertLessEqual(len(tokens.live), answers.MAX_TOKENS)
        self.assertEqual("unknown", answers.Tokens().take(tokens.make())[0])          # another server never made it

    def test_a_get_never_writes_and_the_wrong_link_gets_nothing(self):
        before = os.listdir(self.tmp.name)
        for path in (self.base + "answer", self.base + "answer?card=pick&option=teal", self.base + "p/acme?option=teal"):
            self.request("GET", path)
        self.assertEqual(sorted(before), sorted(os.listdir(self.tmp.name)))
        self.assertFalse(os.path.exists(self.root))
        status, _, _ = self.request("POST", "/b/wrong/answer", "t=x", {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(404, status)

    # ---- refused fields, gone cards, a failing disk
    def test_a_refused_field_shows_the_page_again_with_the_text_kept_and_a_fresh_token(self):
        page = self.page(self.base + "p/acme")
        long = "x" * 25
        status, text, _ = self.post({"card": "say", "text": long}, page=page)
        self.assertEqual(400, status)
        self.assertIn("That is 25 characters; the limit is 20. Shorten it.", text)
        self.assertIn(long, text)
        self.assertIn('aria-invalid="true" autofocus', text)
        self.assertNotEqual(self.token_of(page), self.token_of(text))
        status, text, _ = self.post({"card": "say", "text": " \r\n "}, page=self.page(self.base + "p/acme"))
        self.assertEqual((400, True), (status, "Write an answer first." in text))
        status, text, _ = self.post({"card": "pick", "option": "other", "text": ""}, page=self.page())
        self.assertEqual(400, status)
        self.assertIn('<details class="row project" open>', text)
        self.assertIn('id="ak-acme-pick" open>', text)
        self.assertEqual(1, text.count(" autofocus"))
        self.assertRegex(text, r'<details class="ak-y" open>')                      # "Other" comes back open
        status, text, _ = self.post({"card": "pick", "option": "purple"}, page=self.page())
        self.assertEqual((400, True), (status, "That option is gone." in text))
        self.assertFalse(os.path.exists(self.root))

    def test_a_card_that_changed_or_is_gone_is_410_and_nothing_is_filed(self):
        page = self.page()
        self.write_status([card("pick", "Which colour?", OPTIONS, status="done")] + CARDS[1:])
        self.assertEqual(410, self.post({"card": "pick", "option": "teal"}, page=page)[0])
        self.write_status([card("pick", "Which colour?", {"options": [{"id": "red", "label": "Red"}, {"id": "blue", "label": "Blue"}]})])
        self.assertEqual(400, self.post({"card": "pick", "option": "teal"}, page=self.page())[0])   # the old option is gone, the card is not
        status, _, _ = self.post({"card": "pick", "option": "red"}, page=self.page())
        self.assertEqual(303, status)                                              # the new question takes its own answer
        self.write_status(CARDS)
        self.assertEqual(410, self.post({"card": "plain", "option": "x"}, page=self.page())[0])                   # a card without an ask
        self.assertEqual(410, self.post({"card": "nothere", "option": "x"}, page=self.page())[0])
        self.assertEqual(410, self.post({"card": "pick", "option": "red", "agent": "ghost"}, page=self.page())[0])

    def test_an_old_answer_to_another_question_does_not_count_and_is_replaced(self):
        self.post({"card": "pick", "option": "teal"})
        self.write_status([card("pick", "Which colour, again?", {"options": [{"id": "red", "label": "Red"}, {"id": "blue", "label": "Blue"}]})])
        text = self.page()
        self.assertNotIn("You chose", text)                                         # it asks something else now
        self.assertIn('value="red"', text)
        self.assertEqual(303, self.post({"card": "pick", "option": "red"}, page=text)[0])
        self.assertEqual("red", json.load(open(self.answer_file()))["option"])

    def test_a_disk_that_cannot_be_written_is_500_and_the_card_stays_open(self):
        os.makedirs(os.path.dirname(self.root))
        with open(self.root, "w") as f:                                             # a file where the folder should be
            f.write("x")
        status, text, _ = self.post({"card": "pick", "option": "teal"})
        self.assertEqual(500, status)
        self.assertIn("not saved", text)
        self.assertEqual([], self.told)

    def test_a_card_page_of_a_refusal_has_a_way_back_and_no_agent_text(self):
        status, text, _ = self.post({"card": "pick", "option": "teal"}, Origin="http://evil.example")
        self.assertEqual(403, status)
        self.assertIn('role="alert"', text)
        self.assertIn('href="%s"' % self.base, text)


    # ---- fable's review of board-ask: I1 to I6
    def test_i1_a_page_read_before_the_title_changed_cannot_answer_the_new_question(self):
        page = self.page()
        self.write_status([card("pick", "Run the migration on BETA (live data)?", OPTIONS)] + CARDS[1:])   # same options, other words
        status, text, _ = self.post({"card": "pick", "option": "teal"}, page=page)
        self.assertEqual(410, status)
        self.assertIn('href="%s?open=acme#project-acme"' % self.base, text)
        self.assertFalse(os.path.exists(self.answer_file()))
        self.assertEqual([], self.told)
        self.assertEqual(303, self.post({"card": "pick", "option": "teal"})[0])         # a page read now is fine

    def test_i1_an_answer_does_not_stay_on_a_card_whose_title_or_description_changed_after(self):
        self.post({"card": "pick", "option": "teal"})
        self.assertIn("You chose", self.page())
        self.write_status([card("pick", "Delete ALL backups?", OPTIONS)] + CARDS[1:])
        self.assertNotIn("You chose", self.page())
        self.write_status([dict(card("pick", "Which colour?", OPTIONS), desc="now it costs money")] + CARDS[1:])
        self.assertNotIn("You chose", self.page())
        self.write_status(CARDS)
        self.assertIn("You chose", self.page())                                          # the question it was given to again

    def test_i2_a_request_a_proxy_passed_on_is_not_local_whatever_its_host_says(self):
        page = self.page()
        for name, value in (("X-Forwarded-For", "100.64.0.9"), ("X-Forwarded-Host", "x"), ("Forwarded", "for=1.2.3.4"),
                            ("X-Forwarded-Proto", "https"), ("X-Real-IP", "100.64.0.9"), ("Via", "1.1 proxy"),
                            ("CF-Connecting-IP", "198.51.100.7"),
                            ("Tailscale-User-Login", "demo-user@example.org"), ("Tailscale-Funnel-Request", "?1")):
            self.assertEqual(403, self.post({"card": "pick", "option": "teal"}, page=page, **{name: value})[0], name)
        self.assertFalse(os.path.exists(self.root))
        self.assertEqual([], self.told)

    def test_i3_many_posts_at_once_for_one_card_give_one_answer_and_no_500(self):
        self.post({"card": "pick", "option": "teal"})                                    # an old answer file is there
        self.write_status([card("pick", "Which colour, now?", OPTIONS)] + CARDS[1:])
        pages = [self.page() for _ in range(5)]                                         # the listen queue of the server is 5
        codes, gate = [], threading.Barrier(5)

        def go(page, i):
            gate.wait()
            codes.append(self.post({"card": "pick", "option": "white" if i % 2 else "teal"}, page=page)[0])
        threads = [threading.Thread(target=go, args=(page, i)) for i, page in enumerate(pages)]
        [th.start() for th in threads]
        [th.join() for th in threads]
        self.assertEqual({303: 1, 409: 4}, {c: codes.count(c) for c in set(codes)})
        self.assertEqual(2, len(self.told))                                              # the first answer, and this one: told once each
        self.assertEqual(self.told[-1][0]["option"], json.load(open(self.answer_file()))["option"])

    def test_i4_an_answer_file_nobody_can_read_is_409_and_nothing_is_written(self):
        os.makedirs(os.path.dirname(self.answer_file()))
        for junk in ("not json at all", '{"card": "pick"}', "[]", "\x00" * 10):
            with open(self.answer_file(), "w") as f:
                f.write(junk)
            status, text, _ = self.post({"card": "pick", "option": "teal"})
            self.assertEqual(409, status, junk)
            self.assertEqual(junk, open(self.answer_file()).read())
        self.assertEqual([], self.told)

    def test_i4_an_agent_folder_that_is_a_link_is_not_followed(self):
        elsewhere = os.path.join(self.tmp.name, "elsewhere")
        os.makedirs(elsewhere)
        os.makedirs(self.root)
        os.symlink(elsewhere, os.path.join(self.root, "demo-dev"))
        self.assertEqual(500, self.post({"card": "pick", "option": "teal"})[0])
        self.assertEqual([], os.listdir(elsewhere))
        self.assertEqual([], self.told)

    def test_i5_five_hundred_chinese_characters_fit_in_other(self):
        text = "字" * 500
        status, _, _ = self.post({"card": "pick", "option": "other", "text": text})
        self.assertEqual(303, status)
        self.assertEqual(text, json.load(open(self.answer_file()))["text"])

    def test_i6_a_reader_who_cannot_answer_here_gets_no_form_and_no_token(self):
        before = len(self.server.board.tokens.live)
        for headers in ({"Host": "demo.example-tailnet.ts.net"}, {"X-Forwarded-For": "100.64.0.9"}, {"Tailscale-User-Login": "demo-user@example.org"}):
            status, text, _ = self.request("GET", self.base, headers=headers)
            self.assertEqual(200, status)
            self.assertNotIn("<form", text)
            self.assertNotIn('name="t"', text)
            self.assertIn(i18n.t("ask.remote", who="demo-dev"), text)
            self.assertNotIn("Second yes", text)                                           # nothing to press, so no "one more confirmation"
            self.assertNotIn("Answer here", text)                                           # the small line is the plain one again
            self.assertIn("Reply to demo-dev", text)
        self.assertEqual(before, len(self.server.board.tokens.live))

    def test_i6_a_stranger_opening_the_page_many_times_cannot_push_out_the_users_token(self):
        page = self.page()
        for _ in range(answers.MAX_TOKENS + 50):
            self.request("GET", self.base, headers={"Host": "demo.example-tailnet.ts.net"})
        self.assertEqual(303, self.post({"card": "pick", "option": "teal"}, page=page)[0])


class CleanTest(unittest.TestCase):
    def test_text_is_cleaned_trimmed_and_limited(self):
        self.assertEqual("a b c", answers.clean("a\r\nb\tc\x00‮", 10))
        for raw, code in (("", "empty"), (" \n\t ", "empty"), ("\x07", "empty"), ("x" * 11, "long"), (None, "empty")):
            with self.assertRaises(answers.Refused) as caught:
                answers.clean(raw, 10)
            self.assertEqual(code, caught.exception.code)
        self.assertEqual(500, len(answers.clean("y" * 500, 9999)))                   # never more than 500
        with self.assertRaises(answers.Refused):
            answers.clean("y" * 501, 9999)

    def test_choose_checks_the_option_against_the_card(self):
        ask = {"kind": None, "options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], "text": None}
        self.assertEqual(("a", None), answers.choose(ask, "a", None))
        self.assertEqual(("other", "hi"), answers.choose(ask, "other", "hi"))
        for option, text in (("c", None), (None, None), ("a", "smuggled")):
            with self.assertRaises(answers.Refused):
                answers.choose(ask, option, text)
        box = {"kind": None, "options": None, "text": {"max": 5, "hint": ""}}
        self.assertEqual((None, "hello"), answers.choose(box, None, "hello"))
        with self.assertRaises(answers.Refused):
            answers.choose(box, "other", "hello")

    def test_both_languages_have_every_word(self):
        for key in ("ask.pick", "ask.other", "ask.send", "ask.twice", "kind.keys", "ask.403_h", "ask.409_text", "ask.lost_line"):
            self.assertIn(key, i18n.EN)
            self.assertIn(key, i18n.ZH)


if __name__ == "__main__":
    unittest.main()
