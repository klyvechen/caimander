#!/usr/bin/env python3
"""For CI only: a copy of deploy/hub/nftables-vm.conf with the lists filled the way an owner fills them, so that `nft -c` sees that shape
too. Documentation addresses only (192.0.2/24, 198.51.100/24, 203.0.113/24).

    nft_sample.py <nftables-vm.conf> <output>             tailscale (100 elements), mirror and ntp as sets over several lines
    nft_sample.py <nftables-vm.conf> <output> --overlap   github_raw inside github's range, to see what nft says about it"""
import re
import sys


def many(name, addresses):
    rows = [", ".join(addresses[i:i + 8]) for i in range(0, len(addresses), 8)]
    return "define %s = {\n    %s\n}" % (name, ",\n    ".join(rows))


def fill(text, overlap=False):
    if overlap:
        sets = {"github_raw": "define github_raw = { 203.0.113.128/25 }"}
    else:
        sets = {"tailscale": many("tailscale", ["192.0.2.%d" % n for n in range(1, 101)]),
                "mirror": many("mirror", ["198.51.100.%d" % n for n in range(80, 90)] + ["203.0.113.80"]),
                "ntp": many("ntp", ["198.51.100.123", "192.0.2.123", "203.0.113.123"])}
    for name, line in sets.items():
        text, n = re.subn(r"(?m)^define %s\s*=.*$" % name, lambda _: line, text)
        if n != 1:
            raise SystemExit("no define of " + name)
    return text


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) not in (2, 3) or (len(args) == 3 and args[2] != "--overlap"):
        sys.exit("usage: nft_sample.py <file> <output> [--overlap]")
    with open(args[0], encoding="utf-8") as source:
        filled = fill(source.read(), len(args) == 3)
    with open(args[1], "w", encoding="utf-8") as out:
        out.write(filled)
