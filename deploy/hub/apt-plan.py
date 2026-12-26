#!/usr/bin/env python3
"""Reads the output of `apt-get -s ...` so that no list of packages is built by hand.

    apt-plan.py new PLAN            the packages the plan installs that were not there (never the upgraded ones)
    apt-plan.py upgrades PLAN       the packages the plan upgrades
    apt-plan.py check-install PLAN  fails on a removal, or a change to the container engine, the kernel or a graphics driver
    apt-plan.py check-remove PLAN NEW_FILE   fails when the plan removes anything that is not in NEW_FILE, or a base package"""
import re
import sys

ENGINE_KERNEL_DRIVER = r"^(docker|containerd|runc|linux-(image|headers|modules)|.*nvidia|.*amdgpu|xserver-xorg-video|firmware-)"
BASE = ENGINE_KERNEL_DRIVER + r"|^(systemd|udev|libsystemd|libudev|libc6$|openssh)"


def parse(text):
    """(new, upgraded, removed) names from `Inst name (...)`, `Inst name [old] (...)` and `Remv name [...]` lines."""
    new, upgraded, removed = [], [], []
    for line in text.splitlines():
        words = line.split()
        if len(words) < 2 or words[0] not in ("Inst", "Remv"):
            continue
        if words[0] == "Remv":
            removed.append(words[1])
        elif len(words) > 2 and words[2].startswith("["):
            upgraded.append(words[1])
        else:
            new.append(words[1])
    return new, upgraded, removed


def main(command, path, new_file=None):
    with open(path, encoding="utf-8") as f:
        new, upgraded, removed = parse(f.read())
    if command in ("new", "upgrades"):
        print("\n".join(new if command == "new" else upgraded))
        return None
    if command == "check-install":
        bad = removed + [n for n in new + upgraded if re.search(ENGINE_KERNEL_DRIVER, n)]
    else:
        with open(new_file, encoding="utf-8") as f:
            ours = set(f.read().split())
        bad = [n for n in removed if n not in ours or re.search(BASE, n)] + new + upgraded
    return "STOP: " + " ".join(bad) if bad else None


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("new", "upgrades", "check-install", "check-remove"):
        sys.exit("usage: apt-plan.py new|upgrades|check-install PLAN, or check-remove PLAN NEW_FILE")
    sys.exit(main(*sys.argv[1:]))
