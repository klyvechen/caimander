# Tailscale admin console: changing the rules before the hub VM joins (the user, in person)

Traditional Chinese: `tailnet-acl.zh-TW.md`.
**Done on day one, after the second reboot passed** (step A.3 of the build). Not done that day: no libvirt on day two. **Do not change the rules while
away from home**; do it on the day back.
The aim: the VM **can start no connection to any** tailnet device. This version is the smallest change: it changes only who may be a source, not where
anyone can go.
What you fill in stays in the console; it does not go into the repository.

1. Open **Access controls** in the admin console.
2. **Copy the whole policy first and keep it on your own computer.** Pasting it back whole is the undo. Changing rules does not lock you out of the console.
3. On the **Machines** page note **every existing tag**, and whether there is a subnet router, an exit node or a device someone shared with you.
4. Add under `tagOwners` (create the block if there is none):

```json
"tagOwners": {
  "tag:hub-vm": ["autogroup:admin"],
},
```

5. **Write the tests first, then change the rules.** Put **every** connection you use now into `accept` (also tagged machines that connect to others). A
missed one is then refused when you save:

```json
"tests": [
  {"src": "<your account>", "accept": ["<address of a destination in use>:<port>"]},
  {"src": "tag:<an existing tag>", "accept": ["<address it connects to>:<port>"]},
  {"src": "tag:hub-vm", "deny": ["<address of any existing device>:22"]},
],
```

6. Find the rule whose source is `"*"` (`"src": ["*"]`). **Change its source only**; the destinations stay as they are:

```json
"src": ["autogroup:member", "tag:<one entry for every existing tag>"]
```

   - **Do not list `tag:hub-vm`**: no rule's source may contain it (`*` contains it too).
   - `autogroup:member` does not hold users you share with. If you share a device with someone, or use a subnet router or an exit node, stop and ask the PM.
   - Treat any other rule with `"*"` as a source the same way.
7. If any entry of the `"ssh"` block has a destination that includes `tag:hub-vm`, remove it (the VM does not run Tailscale SSH).
8. **Save.** Expect: saved. Failing `tests` keep it from saving; fix as the message says, do not delete the tests. (A test of a tag that has no device at
   the moment may fail too.)
9. Really check that the connections you use still work. Something does not: paste the whole old policy back and tell the PM which one.
10. You open and approve the address `tailscale up` prints in the VM. Then check under **Machines** that it has `tag:hub-vm` and no SSH.

No auth key is needed.

**The price:** this version does not limit who can reach the VM: other tagged machines and your devices reach every port of it, held back by the VM's own
firewall (only 22 open) and by sshd's `AllowUsers`. Measure it after the build (launch checklist A5). Once all is well, the rules can be tightened to
you alone on 22 and 443.
