"""M10.1: remotes[].herdr_bin and caimander_bin go into the ssh command, so the rules are strict."""
import json
import os
import stat
import tempfile
import unittest
from unittest import mock

from caimander import config
from caimander.sources.base import Unavailable
from caimander.sources.herdr import HerdrSource
from caimander.sources.ssh import remote_path
from caimander.usage import remote

# Stands in for ssh: skips the options, then runs the command text in a shell, as the far side would.
FAKE_SSH = """#!/bin/sh
while [ "$1" != "--" ]; do shift; done
shift 2
echo "$1" >> "$FAKE_SSH_LOG"
exec sh -c "$1"
"""
HERDR_OUT = '{"result": {"agents": [{"name": "far-pm", "agent_status": "idle"}]}}'


def remote_config(**item):
    return config._remotes([dict({"machine": "box", "host": "h"}, **item)])[0]


class ConfigTest(unittest.TestCase):
    def test_default_and_good_values(self):
        r = remote_config()
        self.assertEqual(("herdr", "caimander"), (r.herdr_bin, r.caimander_bin))
        r = remote_config(herdr_bin="/opt/herdr/bin/herdr", caimander_bin="~/.local/bin/caimander")
        self.assertEqual(("/opt/herdr/bin/herdr", "~/.local/bin/caimander"), (r.herdr_bin, r.caimander_bin))

    def test_injection_is_a_config_error(self):
        bad = ["/x; rm -rf /", "/x$(id)", "/x`id`", "/x y", "/x\ty", "/x\n", "/x\n/y", "/../x", "/a/../b", "~/../x",
               "~/a..b", "x/herdr", "herdr2", "~", "~/", "/", "~user/x", "/x'y", '/x"y', "/x|y", "/x&y", "/x>y",
               "/x$HOME", "/x*", "/x\\y", "/é", "/" + "a" * 201, "", None, 5, ["/x"], True]
        for key in ("herdr_bin", "caimander_bin"):
            for value in bad:
                with self.assertRaises(ValueError, msg="%s=%r" % (key, value)):
                    remote_config(**{key: value})

    def test_path_in_the_command(self):
        self.assertEqual('"$HOME"/.local/bin/caimander', remote_path("~/.local/bin/caimander"))
        self.assertEqual("/opt/caimander", remote_path("/opt/caimander"))
        self.assertEqual("herdr", remote_path("herdr"))


class FakeSshTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = self.dir.name
        os.makedirs(d + "/bin")
        os.makedirs(d + "/hm/my tools")  # a $HOME with a space must not split the command
        self.log = d + "/log"
        with open(d + "/bin/ssh", "w") as f:
            f.write(FAKE_SSH)
        os.chmod(d + "/bin/ssh", 0o755)
        patch = mock.patch.dict(os.environ, {"PATH": d + "/bin:" + os.environ["PATH"], "FAKE_SSH_LOG": self.log,
                                             "HOME": d + "/hm/my tools"})
        patch.start()
        self.addCleanup(patch.stop)

    def program(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("#!/bin/sh\necho '%s'\n" % text)
        os.chmod(path, 0o755)

    def sent(self):
        with open(self.log) as f:
            return f.read().splitlines()

    def test_herdr_by_absolute_and_home_path(self):
        d = self.dir.name
        self.program(d + "/opt/herdr", HERDR_OUT)
        self.program(d + "/hm/my tools/.local/herdr", HERDR_OUT)
        for program, line in ((d + "/opt/herdr", d + "/opt/herdr agent list"),
                              ("~/.local/herdr", '"$HOME"/.local/herdr agent list')):
            snaps = HerdrSource("box", "h", program).collect()
            self.assertEqual(["far-pm"], [s.agent for s in snaps])
            self.assertEqual(line, self.sent()[-1])

    def test_default_is_unchanged(self):
        self.program(self.dir.name + "/bin/herdr", HERDR_OUT)
        HerdrSource("box", "h").collect()
        self.assertEqual(["herdr agent list"], self.sent())

    def test_caimander_by_home_path(self):
        self.program(self.dir.name + "/hm/my tools/bin/caimander", "not json")
        with self.assertRaises(Unavailable):
            remote.fetch("h", "~/bin/caimander")
        self.assertEqual(['"$HOME"/bin/caimander usage --json'], self.sent())
        with self.assertRaises(Unavailable):
            remote.fetch("h")
        self.assertEqual("caimander usage --json", self.sent()[-1])


if __name__ == "__main__":
    unittest.main()
