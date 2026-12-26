"""The small programs of the VM build on the host: the list of packages to take back, the VM's address range, the forward rules."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HUB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deploy", "hub")

PLAN = """Inst demo-new (1.0 demo [amd64])
Inst demo-base [1.0] (1.1 demo [amd64])
Inst demo-lib (2.0 demo [amd64]) []
Conf demo-new (1.0 demo [amd64])
"""


class HostBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def put(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def apt(self, *args):
        done = subprocess.run([sys.executable, os.path.join(HUB, "apt-plan.py")] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True)
        return done.returncode, done.stdout, done.stderr

    def test_the_list_to_take_back_holds_only_what_was_new(self):
        plan = self.put("plan", PLAN)
        self.assertEqual(["demo-new", "demo-lib"], self.apt("new", plan)[1].split())
        self.assertEqual(["demo-base"], self.apt("upgrades", plan)[1].split())

    def test_an_install_plan_that_removes_or_touches_engine_kernel_or_driver_stops(self):
        self.assertEqual(0, self.apt("check-install", self.put("ok", PLAN))[0])
        for line in ("Remv demo-old [1.0]", "Inst containerd.io [1] (2 x)", "Inst linux-image-9 (1 x)", "Inst libnvidia-demo [1] (2 x)"):
            code, _, said = self.apt("check-install", self.put("bad", PLAN + line + "\n"))
            self.assertEqual((1, True), (code, "STOP" in said), line)

    def test_a_removal_takes_only_what_was_new_and_never_a_base_package(self):
        new = self.put("new", "demo-new\ndemo-lib\nudev\n")
        self.assertEqual(0, self.apt("check-remove", self.put("ok", "Remv demo-new [1.0]\nRemv demo-lib [2.0]\n"), new)[0])
        for name in ("demo-base", "udev"):
            self.assertEqual(1, self.apt("check-remove", self.put("bad", "Remv %s [1.0]\n" % name), new)[0], name)

    def fake(self, name, body):
        folder = os.path.join(self.tmp, "bin")
        os.makedirs(folder, exist_ok=True)
        os.chmod(self.put(os.path.join("bin", name), "#!/bin/sh\n" + body + "\n"), 0o755)
        return {"PATH": folder + ":/usr/bin:/bin", "S": self.tmp}

    def test_the_vm_range_is_refused_when_it_overlaps_or_is_outside_ten(self):
        env = self.fake("ip", 'case "$*" in "-4 route") echo "10.20.0.0/16 dev demo0" ;; *) echo "inet 192.0.2.5/24 eth0" ;; esac')
        out = os.path.join(self.tmp, "net.xml")

        def render(prefix):
            return subprocess.run([sys.executable, os.path.join(HUB, "net-render.py"), prefix, out], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode

        for prefix in ("10.20.5", "192.168.9", "172.20.0", "100.64.0", "10.1", "x.y.z"):
            self.assertEqual(1, render(prefix), prefix)
            self.assertFalse(os.path.exists(out))
        self.assertEqual(0, render("10.99.7"))
        with open(out) as f:
            text = f.read()
        self.assertNotIn("__HUB_NET__.", text)
        for address in ("10.99.7.1", "10.99.7.10", "10.99.7.20"):
            self.assertIn("'%s'" % address, text)

    def test_the_forward_rules_are_added_once_and_removed_entirely(self):
        env = self.fake("iptables", 'op=$1; shift; key=$(echo "$*" | tr -c "a-zA-Z0-9" _)\n'
                        'case "$op" in -C) [ -e "$S/$key" ] ;; -I) echo "$key" >> "$S/inserted"; touch "$S/$key" ;; -D) rm "$S/$key" ;; esac')

        def run(command):
            return subprocess.run(["sh", os.path.join(HUB, "hub-vm-forward.sh"), command], env=env, stdout=subprocess.PIPE,
                                  universal_newlines=True, check=True).stdout

        run("add")
        run("add")
        with open(os.path.join(self.tmp, "inserted")) as f:
            self.assertEqual(2, len(f.read().split()))
        self.assertEqual(2, run("status").count("present:"))
        run("remove")
        run("remove")
        self.assertEqual(2, run("status").count("absent:"))


class HostFilesTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(HUB, name), encoding="utf-8") as f:
            return f.read()

    def test_every_drop_of_the_guard_is_counted(self):
        drops = [line for line in self.read("nftables-host.nft").splitlines() if line.strip().startswith("iifname") and " drop" in line]
        self.assertEqual(5, len(drops))
        for line in drops:
            self.assertIn("counter drop", line)

    def test_libvirtd_cannot_start_without_the_guards_table(self):
        drop_in = self.read("libvirtd-after-guard.conf")
        for line in ("Requires=hub-host-guard.service", "After=hub-host-guard.service", "ExecStartPre=/usr/sbin/nft list table inet hub_vm_guard"):
            self.assertIn("\n%s\n" % line, drop_in)

    def test_the_forward_unit_needs_the_guard_and_uses_the_bridge_the_guard_limits(self):
        unit = self.read("hub-vm-forward.service")
        self.assertIn("Requires=hub-host-guard.service", unit)
        self.assertIn("RemainAfterExit=yes", unit)
        self.assertIn('define vm_if    = "virbr-hub"', self.read("nftables-host.nft"))
        self.assertIn("bridge=virbr-hub", self.read("hub-vm-forward.sh"))


if __name__ == "__main__":
    unittest.main()
