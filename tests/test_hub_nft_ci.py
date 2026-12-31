"""The CI job that parses the hub's firewall files (docs/hub-workflow.yml, `nft`), and the filled copy it makes."""
import ipaddress
import os
import re
import unittest
import importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


spec = importlib.util.spec_from_file_location("nft_sample", os.path.join(ROOT, "scripts", "nft_sample.py"))
nft_sample = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nft_sample)


class NftJobTest(unittest.TestCase):
    def setUp(self):
        text = read("docs", "hub-workflow.yml")
        self.job = text[text.index("\n  nft:\n"):text.index("\n  tests:\n")]

    def test_it_runs_on_a_push_and_by_hand_never_for_a_pull_request_on_the_vms_release_and_only_reads(self):
        self.assertIn("if: github.event_name == 'push' || github.event_name == 'workflow_dispatch'", self.job)
        self.assertNotIn("pull_request", self.job)
        self.assertIn("runs-on: ubuntu-24.04", self.job)
        self.assertIn("permissions:\n      contents: read", self.job)
        self.assertNotIn("secrets.", self.job)
        self.assertRegex(self.job, r"actions/checkout@[0-9a-f]{40} ")
        self.assertIn("persist-credentials: false", self.job)

    def test_both_files_are_checked_and_nothing_is_loaded(self):
        for name in ("deploy/hub/nftables-host.nft", "deploy/hub/nftables-vm.conf"):
            self.assertIn("sudo nft -c -f %s" % name, self.job)
        for line in re.findall(r"sudo nft (-[^\n]*)", self.job):
            self.assertTrue(line.startswith(("-c -f", "--version")), line)

    def test_the_filled_copy_has_long_lists_over_several_lines_of_documentation_addresses(self):
        filled = nft_sample.fill(read("deploy", "hub", "nftables-vm.conf"))
        tailscale = re.search(r"(?ms)^define tailscale = \{\n(.*?)\n\}", filled).group(1)
        self.assertEqual(100, len(re.findall(r"\d+\.\d+\.\d+\.\d+", tailscale)))
        self.assertGreater(tailscale.count("\n"), 5)
        allowed = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]
        for name in ("tailscale", "mirror", "ntp"):
            block = re.search(r"(?ms)^define %s = \{(.*?)\}" % name, filled).group(1)
            for address in re.findall(r"\d+\.\d+\.\d+\.\d+", block):
                self.assertTrue(any(ipaddress.ip_address(address) in n for n in allowed), address)
        self.assertIn("define github_raw = { 203.0.113.128/25 }", nft_sample.fill(read("deploy", "hub", "nftables-vm.conf"), True))

    def test_the_examples_of_one_rule_do_not_overlap(self):
        conf = read("deploy", "hub", "nftables-vm.conf")
        ranges = [ipaddress.ip_network(re.search(r"define %s\s*= \{ (\S+) \}" % n, conf).group(1)) for n in ("github", "github_raw")]
        self.assertFalse(ranges[0].overlaps(ranges[1]))


if __name__ == "__main__":
    unittest.main()
