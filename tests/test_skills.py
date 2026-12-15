"""Skill uses per card (SPEC 7.1): the Skill tool and typed /name, matched like tokens, counted once."""
import json
import os
import sqlite3
import unittest

from caimander import board, config, i18n, usage

from .test_usage import NOW, SECRET, Case, snap

LOG = ".claude/projects/p/s1.jsonl"
NAME = {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"}
LOOKS_LIKE_A_KEY = "-".join(["sk", "made", "up" * 6, "x1"])  # built here: no key-like text in the file


class SkillTest(Case):
    def setUp(self):
        super().setUp()
        self.addCleanup(i18n.set_lang, "en")

    def call(self, message_id, skill, tool_id=None, hours_ago=1, **fields):
        """An assistant line (with its token numbers) that calls the Skill tool."""
        line = self.assistant(message_id, 1, hours_ago=hours_ago, **fields)
        line["message"]["content"] = [
            {"type": "text", "text": SECRET},
            {"type": "tool_use", "id": tool_id or "toolu_01" + message_id, "name": "Skill",
             "input": {"skill": skill, "args": SECRET}}]
        return line

    def typed(self, ident, text, hours_ago=1, **fields):
        return dict({"type": "user", "uuid": ident, "sessionId": "s1", "timestamp": self.assistant("x", 1, hours_ago=hours_ago)["timestamp"],
                     "cwd": self.home + "/" + SECRET, "gitBranch": "main",
                     "message": {"role": "user", "content": text}}, **fields)

    def command(self, ident, name, **fields):
        return self.typed(ident, "<command-message>%s</command-message>\n<command-name>/%s</command-name>\n"
                          "<command-args>%s</command-args>" % (name, name, SECRET), **fields)

    def table(self, *snaps, **settings):
        self.config = self.config._replace(**settings)
        return self.run_usage(*(snaps or (snap("demo-dev", "acme", "oauth"),)))[1].skills.get("acme")

    def test_both_sources_are_counted_and_builtin_commands_are_not(self):
        self.append(LOG, NAME, self.call("m1", "ponytail:ponytail"), self.call("m2", "commit"),
                    self.command("u1", "commit"), self.command("u2", "clear"), self.command("u3", "compact"),
                    self.typed("u4", "no command here"),
                    {"type": "user", "uuid": "u5", "sessionId": "s1", "timestamp": self.call("z", "x")["timestamp"],
                     "message": {"role": "user", "content": [
                         {"type": "tool_result", "content": "<command-name>/commit</command-name>"}]}})
        table = self.table()
        self.assertEqual({"oauth": {"ponytail:ponytail": 1, "commit": 2}}, table)

    def test_calls_that_are_not_skills_or_have_bad_names_are_ignored(self):
        other = self.call("m1", "commit")
        other["message"]["content"][1]["name"] = "Bash"
        bad = self.call("m2", "has space")
        long = self.call("m3", "x" * 65)
        notext = self.call("m4", "commit")
        notext["message"]["content"][1]["input"] = {"skill": 5}
        noid = self.call("m5", "commit")
        del noid["message"]["content"][1]["id"]
        self.append(LOG, NAME, other, bad, long, notext, noid)
        self.assertIsNone(self.table())

    def test_branch_then_single_doing_card_then_unassigned(self):
        self.append(LOG, NAME, self.call("m1", "a", branch="feat/login-page"), self.call("m2", "b"),
                    self.call("m3", "c", hours_ago=72))  # before the doing card
        table = self.table(snap("demo-dev", "acme", "oauth", hours_ago=48), snap("demo-pm", "acme", "login-page"))
        self.assertEqual({"login-page": {"a": 1}, "oauth": {"b": 1}, None: {"c": 1}}, table)

    def test_reading_again_never_counts_twice(self):
        self.append(LOG, NAME, self.call("m1", "a"), self.command("u1", "b"))
        self.assertEqual({"oauth": {"a": 1, "b": 1}}, self.table())
        self.assertEqual({"oauth": {"a": 1, "b": 1}}, self.table())
        # the same response logged again as it streams, and a new one
        self.append(LOG, self.call("m1", "a"), self.call("m3", "a"))
        self.assertEqual({"oauth": {"a": 2, "b": 1}}, self.table())

    def test_an_older_ledger_is_read_once_for_skills_and_tokens_stay(self):
        self.append(LOG, NAME, self.call("m1", "a"))
        before = self.run_usage(snap("demo-dev", "acme", "oauth"))[1]
        db = os.path.join(self.home, ".cache/caimander/state.db")
        with sqlite3.connect(db) as con:  # what a version without skills left behind
            con.execute("DROP TABLE skill_uses")
            memo = json.loads(con.execute("SELECT value FROM memo").fetchone()[0])
            del memo["skills_read"]
            con.execute("UPDATE memo SET value = ?", (json.dumps(memo),))
        after = self.run_usage(snap("demo-dev", "acme", "oauth"))[1]
        self.assertEqual({"oauth": {"a": 1}}, after.skills["acme"])
        self.assertEqual((before.this_week, before.projects), (after.this_week, after.projects))
        self.assertEqual(after, self.run_usage(snap("demo-dev", "acme", "oauth"))[1])

    def test_only_a_message_that_begins_with_the_tags_is_a_typed_command(self):
        tag = "<command-name>/quoted</command-name>"
        self.append(LOG, NAME, self.typed("u1", "the log says %s, why?" % tag),
                    self.typed("u2", "This session is being continued. Summary: %s" % tag),
                    self.typed("u3", [{"type": "text", "text": "pasted:\n<command-message>quoted</command-message>\n" + tag}]),
                    self.typed("u4", "  \n<command-name>/first</command-name>"),
                    self.typed("u5", "<command-message>second</command-message>\n<command-name>/second</command-name>"))
        self.assertEqual({"oauth": {"first": 1, "second": 1}}, self.table())

    def test_typed_rows_of_an_older_rule_are_redone_once(self):
        self.append(LOG, NAME, self.command("u1", "commit"), self.call("m1", "a"))
        self.table()
        db = os.path.join(self.home, ".cache/caimander/state.db")
        with sqlite3.connect(db) as con:  # as the first version left it
            con.execute("INSERT INTO skill_uses SELECT 'u:old', day, agent, project, feature, 'clear', at"
                        " FROM skill_uses LIMIT 1")
            memo = json.loads(con.execute("SELECT value FROM memo").fetchone()[0])
            memo["skills_read"] = True
            con.execute("UPDATE memo SET value = ?", (json.dumps(memo),))
        self.assertEqual({"oauth": {"a": 1, "commit": 1}}, self.table())
        self.assertEqual({"oauth": {"a": 1, "commit": 1}}, self.table())

    def test_shown_setting_all_none_or_a_list(self):
        self.append(LOG, NAME, self.call("m1", "a"), self.call("m2", "b"), self.call("m3", "b"))
        self.assertEqual({"oauth": {"a": 1, "b": 2}}, self.table(skills="all"))
        self.assertIsNone(self.table(skills="none"))
        self.assertEqual({"oauth": {"b": 2}}, self.table(skills=("b",)))
        self.assertIsNone(self.table(skills=()))

    def test_setting_in_the_config_file(self):
        path = os.path.join(self.home, "c.json")

        def load(value):
            with open(path, "w") as f:
                json.dump({"skills": value}, f)
            return config.load(path).skills

        self.assertEqual("all", config.load(os.path.join(self.home, "none.json")).skills)
        self.assertEqual(("all", "none", ("a", "b:c")), (load("all"), load("none"), load(["a", "b:c"])))
        for bad in ("some", 1, ["a b"], [1], ["x" * 65], ["a"] * 201, {"a": 1}, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                load(bad)

    def test_nothing_but_names_is_stored_and_shown_names_are_masked(self):
        self.append(LOG, NAME, self.call("m1", LOOKS_LIKE_A_KEY), self.command("u1", "plain"))
        data, summary = self.run_usage(snap("demo-dev", "acme", "oauth"))
        i18n.set_lang("en")
        page = board.render_project(data, "acme", {}, summary)
        self.assertIn("plain", page)
        self.assertIn(i18n.t("masked"), page)
        for text in (page, board.render_board(data, {}, summary)):
            self.assertNotIn(LOOKS_LIKE_A_KEY, text)
            self.assertNotIn(SECRET, text)
        for name in os.listdir(os.path.join(self.home, ".cache/caimander")):
            with open(os.path.join(self.home, ".cache/caimander", name), "rb") as f:
                self.assertNotIn(SECRET.encode(), f.read())

    def test_page_has_the_table_only_when_there_is_something_to_show(self):
        self.append(LOG, NAME, self.call("m1", "a", branch="feat/login-page"))
        agents = (snap("demo-dev", "acme", "oauth"), snap("demo-pm", "acme", "login-page"))
        data, summary = self.run_usage(*agents)
        i18n.set_lang("en")
        page = board.render_project(data, "acme", {}, summary)
        self.assertIn('<ul class="sk"><li>a <b>1</b></li></ul>', page)
        self.assertIn("Task login-page", page[page.index("Skills each card used"):])
        self.config = self.config._replace(skills="none")
        data, summary = self.run_usage(*agents)
        self.assertNotIn('class="sk"', board.render_project(data, "acme", {}, summary))
        i18n.set_lang("zh-Hant")
        self.config = self.config._replace(skills="all")
        data, summary = self.run_usage(*agents)
        self.assertIn("每張卡用到的 skill", board.render_project(data, "acme", {}, summary))


if __name__ == "__main__":
    unittest.main()
