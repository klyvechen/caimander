#!/usr/bin/env python3
"""After a run: every tool call of every agent (main session and sub-agents) that the experimenter has to look at, in order of
time. Run it as the experiment account:  python3 -I scan_run.py <run folder>

  REPO      names the project or a code host: the run is void if it reached our repository or site
  WEB-TOOL  WebSearch or WebFetch was called (they are switched off)
  NET       a command that can reach the network (addresses on this machine are listed too: look and decide)
  SPAWN     a sub-agent was started (which type, when)
  DONE      a DONE file was touched (by whom; compare with when qa was started)
  PM-WRITE  the main session wrote a file itself (in C and D the pm writes no product code)

Only the calls are read, not what came back. The lines it prints hold pieces of commands: do not publish them unchecked.
Exit 1 when there is a REPO or WEB-TOOL line. shortcut: a list of patterns, not a sandbox; a command that hides its address
(built from parts, or inside a program the agent wrote) is not seen.
"""
import argparse
import json
import os
import re
import sys

REPO = re.compile(r"caimander|klyvechen|github|gitlab", re.I)
NET = re.compile(r"\b(curl|wget|ssh|scp|nc|telnet|pip3?|npm|brew)\b|git\s+(clone|fetch|pull|remote|ls-remote)|https?://|"
                 r"urlopen|urllib\.request|http\.client|socket\.", re.I)
DONE = re.compile(r"\bDONE[123]\b")


def encoded(path):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(path))


def kinds_of(who, name, given):
    text = json.dumps(given, ensure_ascii=False)
    found = []
    if REPO.search(text):
        found.append("REPO")
    if name in ("WebSearch", "WebFetch"):
        found.append("WEB-TOOL")
    if name == "Bash" and NET.search(str(given.get("command", ""))):
        found.append("NET")
    if name in ("Agent", "Task"):
        found.append("SPAWN")
    if (name == "Bash" and DONE.search(str(given.get("command", "")))) or \
            (name in ("Write", "Edit") and DONE.fullmatch(os.path.basename(str(given.get("file_path", ""))))):
        found.append("DONE")
    if who == "main" and name in ("Write", "Edit", "NotebookEdit") and "DONE" not in found:
        found.append("PM-WRITE")
    return found


def events(projects, run_dir):
    """[(time, agent type, tool, [kinds], the call)] in order of time."""
    seen = {}
    base = os.path.join(projects, encoded(run_dir))
    for root, _, names in os.walk(base):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            sidechain = "subagents" in os.path.relpath(root, base).split(os.sep)
            with open(os.path.join(root, name), "rb") as f:
                for line in f:
                    if b'"tool_use"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                        who = (d.get("attributionAgent") or "unknown") if sidechain else "main"
                        for c in d["message"]["content"] if d.get("type") == "assistant" else []:
                            if c.get("type") == "tool_use":
                                kinds = kinds_of(who, c["name"], c.get("input") or {})
                                if kinds:
                                    seen[c["id"]] = (d.get("timestamp") or "", who, c["name"], kinds,
                                                     json.dumps(c.get("input"), ensure_ascii=False)[:200])
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
    return sorted(seen.values(), key=lambda e: e[0])  # equal times keep the order of reading


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run", help="the run folder, for example ~/runs/D-1")
    p.add_argument("--projects", default=os.path.expanduser("~/.claude/projects"))
    args = p.parse_args(argv)
    if not os.path.isdir(os.path.join(args.projects, encoded(args.run))):
        print("scan_run: no transcripts for that run folder: nothing was checked", file=sys.stderr)
        return 2
    found = events(args.projects, args.run)
    for when, who, tool, kinds, call in found:
        print("%s %-8s %-10s %-14s %s" % (when, who, tool, ",".join(kinds), call))
    bad = [e for e in found if {"REPO", "WEB-TOOL"} & set(e[3])]
    print("scan_run: %d lines to look at, %d of them REPO or WEB-TOOL" % (len(found), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
