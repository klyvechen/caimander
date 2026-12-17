"""chef-budget-bar: the chef's own week on the project page (design/guard-check.md 3.2)."""
import glob
import json
import os
import re
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from caimander import board, collect, i18n
from caimander.sources.base import AgentSnapshot

NOW = datetime(2026, 12, 17, 9, 30, tzinfo=timezone(timedelta(hours=8)))
BUDGET = 300000


def snap(*from_values):
    tasks = tuple({"id": "fix-%d" % i, "title": "Card %d" % i, "desc": "", "status": "todo", "from": v, "agent": "demo-pm", "machine": "laptop"}
                  for i, v in enumerate(from_values))
    return AgentSnapshot("laptop", "demo-pm", "acme", "idle", tasks, NOW)


def usage(chef_used, here, budget=BUDGET, guard=True, stale=None, **kw):
    return board.Usage(0, 0, 0, {"acme": 1000}, guard=guard, guard_stale=stale, agents={"chef": chef_used},
                       agent_budgets={"chef": budget} if budget else {}, agent_projects={"chef": {"acme": here}} if here is not None else {}, **kw)


def page(u, *from_values, lang="en"):
    i18n.set_lang(lang)
    return board.render_project(collect.Collected([snap(*from_values)], (), 1, NOW), "acme", {"acme": 5000}, u)


def bar(html):
    found = re.findall(r'<div class="gd chef [^"]*">.*?</p></div>', html)
    return found[0] if found else ""


class ChefBarTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("en")

    def test_the_numbers_are_the_hooks_and_the_width_is_over_one_point_one(self):
        html = bar(page(usage(41200, 8400), "chef"))
        self.assertIn('class="gd chef g-ok"', html)
        self.assertIn("Chef this week · On track 13%", html)
        self.assertIn("41.2k / 300.0k this week", html)
        self.assertIn("8.4k of it on this project · 1 card opened by the chef", html)
        self.assertIn('style="width:12.5%"', html)             # 13.7% / 1.1, so the 80 % mark of the bar is where the hook warns
        self.assertIn('aria-label="13% of the chef&#x27;s weekly allowance used"'.replace("&#x27;", "'"), html)

    def test_both_languages(self):
        html = bar(page(usage(41200, 8400), "chef", "chef", lang="zh-Hant"))
        self.assertIn("主廚本週額度・用量正常 13%", html)
        self.assertIn("其中用在這個專案 8.4k・主廚開的卡 2 張", html)
        self.assertIn('aria-label="主廚本週額度已用 13%"', html)
        self.assertIn("2 cards opened by the chef", bar(page(usage(1, 1), "chef", "chef")))

    def test_each_level_uses_the_projects_classes_and_adds_no_help_text(self):
        for used, css in ((1000, "g-ok"), (250000, "g-warn"), (300000, "g-hold"), (330000, "g-stop")):
            html = bar(page(usage(used, 10), "chef"))
            self.assertIn('class="gd chef %s"' % css, html, used)
            self.assertEqual(1, html.count("<p "), used)             # the one line of "here", no "what to do"
            self.assertNotIn('class="gh"', html)
        self.assertEqual(100.0, float(re.search(r"width:([\d.]+)%", bar(page(usage(900000, 10), "chef"))).group(1)))
        stale = bar(page(usage(1000, 10, stale=4000), "chef"))
        self.assertIn('class="gd chef g-stale"', stale)

    def test_only_with_a_chef_budget_and_only_where_the_chef_did_something(self):
        self.assertEqual("", bar(page(usage(1000, 10, budget=None), "chef")))           # no agent_budgets
        self.assertEqual("", bar(page(usage(1000, 10, guard=False), "chef")))           # the guard is off
        self.assertEqual("", bar(page(usage(1000, 0))))                                  # no tokens here, no card of the chef's
        self.assertEqual("", bar(page(usage(1000, None), "boss", None)))
        self.assertNotEqual("", bar(page(usage(1000, 0), "chef")))                       # a card is enough
        self.assertNotEqual("", bar(page(usage(1000, 5))))                               # tokens are enough
        self.assertEqual("", bar(page(None)))

    def test_it_sits_under_the_projects_bar_and_never_on_the_board(self):
        html = page(usage(1000, 10), "chef")
        self.assertLess(html.index('class="gd g-'), html.index('class="gd chef'))
        i18n.set_lang("en")
        front = board.render_board(collect.Collected([snap("chef")], (), 1, NOW), {"acme": 5000}, usage(1000, 10))
        self.assertNotIn("gd chef", front)

    def test_the_css_has_no_fixed_width(self):
        css = open(os.path.join(os.path.dirname(board.__file__), "board.css"), encoding="utf-8").read()
        rules = [r for r in re.findall(r"[^}]*\.gd\.chef[^{]*\{[^}]*\}", css)]
        self.assertTrue(rules)
        for rule in rules:
            self.assertNotRegex(rule, r"(?<!max-)(?<!min-)width|white-space:\s*(?!normal)")


def browser():
    import pwd
    home = pwd.getpwuid(os.getuid()).pw_dir      # the tests run with a made-up HOME
    for pattern in (os.environ.get("QA_BROWSER", ""), home + "/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell",
                    home + "/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"):
        found = sorted(glob.glob(pattern)) if pattern else []
        if found:
            return found[-1]
    return None


MEASURE = ('<script>var r={sw:document.documentElement.scrollWidth,iw:window.innerWidth,over:[]};'
           'document.querySelectorAll(".gd.chef, .gd.chef *").forEach(function(e){var b=e.getBoundingClientRect();'
           'if(b.width>0&&(b.right>window.innerWidth+1||b.left<-1))r.over.push((e.className||e.tagName)+":"+Math.round(b.left)+"-"+Math.round(b.right))});'
           'r.n=document.querySelectorAll(".gd.chef").length;document.body.setAttribute("data-m",JSON.stringify(r));</script>')


@unittest.skipUnless(browser(), "no headless browser (set QA_BROWSER)")
class ChefBarWidthTest(unittest.TestCase):
    def test_nothing_sticks_out_at_390_and_320_in_both_languages_and_levels(self):
        with tempfile.TemporaryDirectory() as tmp:
            for lang in ("en", "zh-Hant"):
                for used in (1000, 250000, 300000, 330000):
                    html = page(usage(used, 123456789), *["chef"] * 12, lang=lang)
                    for width in (390, 320):
                        path = os.path.join(tmp, "p.html")
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(html.replace("</body>", MEASURE + "</body>"))
                        done = subprocess.run([browser(), "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--window-size=%d,1600" % width,
                                               "--virtual-time-budget=2000", "--dump-dom", "file://" + path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
                        m = re.search(r'data-m="([^"]*)"', done.stdout.decode("utf-8", "replace"))
                        self.assertTrue(m, (lang, used, width))
                        r = json.loads(m.group(1).replace("&quot;", '"'))
                        self.assertEqual(1, r["n"])
                        self.assertEqual([], r["over"], (lang, used, width))
                        self.assertLessEqual(r["sw"], r["iw"] + 1, (lang, used, width))


if __name__ == "__main__":
    unittest.main()
