#!/usr/bin/env python3
"""On the HOST: fills __HUB_NET__ of libvirt-network.xml with a /24 of the operator's choice and refuses a bad one.

    net-render.py <first three numbers, in 10.0.0.0/8> <output file>

The range must not overlap anything the host has a route or an address in (the home network, container networks), and the bridge's
name must be the one nftables-host.nft limits."""
import ipaddress
import os
import re
import subprocess
import sys


def main(prefix, out):
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        net = ipaddress.ip_network(prefix + ".0/24")
    except ValueError:
        return "not three numbers: " + prefix
    if not net.subnet_of(ipaddress.ip_network("10.0.0.0/8")):
        return "take a range of 10.0.0.0/8 (container networks and home networks usually sit in the others)"
    have = []
    for args in (["ip", "-4", "route"], ["ip", "-4", "addr"]):
        text = subprocess.run(args, check=True, stdout=subprocess.PIPE, universal_newlines=True).stdout
        # an address without a mask (a route to one machine) counts too
        have += re.findall(r"(?<![\d./])(\d+\.\d+\.\d+\.\d+(?:/\d+)?)(?![\d./])", text)
    for found in have:
        if net.overlaps(ipaddress.ip_network(found, strict=False)):
            return "overlaps %s, which the host already has" % found
    with open(os.path.join(here, "libvirt-network.xml"), encoding="utf-8") as f:
        xml = f.read().replace("__HUB_NET__.", prefix + ".")
    with open(os.path.join(here, "nftables-host.nft"), encoding="utf-8") as f:
        guarded = re.search(r'define vm_if\s*=\s*"([^"]+)"', f.read()).group(1)
    if "<bridge name='%s'" % guarded not in xml:
        return "the network's bridge is not %s, the one the guard limits" % guarded
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    return None


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: net-render.py <a.b.c> <output file>")
    sys.exit(main(*sys.argv[1:]))
