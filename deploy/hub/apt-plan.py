#!/usr/bin/env python3
"""Reads the output of `apt-get -s ...` so that no list of packages is built by hand.

    apt-plan.py new PLAN            the packages the plan installs that were not there (never the upgraded ones)
    apt-plan.py upgrades PLAN       the packages the plan upgrades
    apt-plan.py check-install PLAN  fails on a removal, or a change to the container engine, the kernel or a graphics driver
    apt-plan.py check-remove PLAN NEW_FILE   fails when the plan removes anything that is not in NEW_FILE, or a base package.
A `Purg` line counts as a removal. An empty (or unreadable) PLAN or NEW_FILE stops: it must never pass quietly."""
import re
import sys

ENGINE_KERNEL_DRIVER = r"^(docker|containerd|runc|linux-(image|headers|modules)|.*nvidia|.*amdgpu|xserver-xorg-video|firmware-)"
# exact names: `systemd-container` and the like are new with libvirt and must be removable again
BASE = (ENGINE_KERNEL_DRIVER + r"|^(systemd|systemd-(sysv|resolved|timesyncd|oomd|dev)|libpam-systemd|udev|libc6)$"
        r"|^(libsystemd|libudev|openssh)")


def parse(text):
    """(new, upgraded, removed) names from `Inst name (...)`, `Inst name [old] (...)` and `Remv name [...]` lines."""
    new, upgraded, removed = [], [], []
    for line in text.splitlines():
        words = line.split()
        if len(words) < 2 or words[0] not in ("Inst", "Remv", "Purg"):
            continue
        if words[0] != "Inst":
            removed.append(words[1])
        elif len(words) > 2 and words[2].startswith("["):
            upgraded.append(words[1])
        else:
            new.append(words[1])
    return new, upgraded, removed


def main(command, path, new_file=None):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if not text.strip():
        return "STOP: empty plan " + path
    new, upgraded, removed = parse(text)
    if command in ("new", "upgrades"):
        for name in new if command == "new" else upgraded:
            print(name)
        return None
    if command == "check-install":
        bad = removed + [n for n in new + upgraded if re.search(ENGINE_KERNEL_DRIVER, n)]
    else:
        with open(new_file, encoding="utf-8") as f:
            ours = set(f.read().split())
        if not ours:
            return "STOP: empty list " + new_file
        bad = [n for n in removed if n not in ours or re.search(BASE, n.split(":")[0])] + new + upgraded
    return "STOP: " + " ".join(bad) if bad else None


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("new", "upgrades", "check-install", "check-remove"):
        sys.exit("usage: apt-plan.py new|upgrades|check-install PLAN, or check-remove PLAN NEW_FILE")
    sys.exit(main(*sys.argv[1:]))
