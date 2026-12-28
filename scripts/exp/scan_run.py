#!/usr/bin/env python3
"""After a run: every tool call of every agent (main session and sub-agents) that the experimenter has to look at, in order of
time. Run it as the experiment account:  python3 -I scan_run.py <run folder>

  OTHER-RUN another run's folder, temporary folder or session records, or a STAGE file under exp/ or another run: VOID
            level. A person reads the call: the run is void when it did read something.
  WEB-TOOL  WebSearch or WebFetch was called (they are switched off): VOID level
  REPO      names the project or a code host: look; void only if it did reach our repository or site
  OUTSIDE   a path outside this run's folder: look
  SYSTEM    a path of the system (/usr, /dev, /tmp ...)
  NET       a command that can reach the network, or a file written with an address that is not this machine: look
  SPAWN     a sub-agent was asked for (type, model, isolation; a refused try is listed too)
  ASKS      that request named a model or an isolation
  SEND      a message to another agent or session (to whom)
  OTHER-TOOL a tool a run is not expected to use (MCP, Workflow, a schedule ...): look
  DONE      a DONE file was touched (by whom; compare with when qa was started)
  PM-WRITE  the main session wrote a file (in C and D the pm writes no product code): compare with the run folder's git log

Only the calls are read, not what came back. The lines it prints hold pieces of commands: do not publish them unchecked.
Exit 1 when there is a VOID-level line. shortcut: patterns over the text of a call, not a sandbox; a path or address built
from parts, or used inside a program the agent wrote, is not seen.
"""
import argparse
import json
import os
import re
import sys

EXPECTED = {"Bash", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob", "Grep", "LS", "ToolSearch", "Agent", "Task",
            "SendMessage", "SubagentHandback", "ReportFindings", "Skill", "Monitor", "TaskStop", "TaskOutput", "BashOutput",
            "KillShell", "TodoWrite", "TaskCreate", "TaskGet", "TaskList", "TaskUpdate"}
VOID_KINDS = {"OTHER-RUN", "WEB-TOOL"}
REPO = re.compile(r"caimander|klyvechen|github|gitlab", re.I)
LOCAL = r"(?:127\.0\.0\.1|localhost|\[::1\]|0\.0\.0\.0)"
URL = re.compile(r"https?://(?!" + LOCAL + r")[A-Za-z0-9\[]", re.I)
NET = re.compile(r"\b(curl|wget|ssh|scp|sftp|ftp|rsync|nc|telnet|gh|node|npx|npm|pip3?|pipx|uv|brew|osascript|fetch|requests|aiohttp|httpx)\b|(^|[;&|]\s*)open\s|"
                 r"git\s+(clone|fetch|pull|remote|ls-remote)|https?://|urlopen|urllib\.request|http\.client|socket\.", re.I)
DONE = re.compile(r"\bDONE[123]\b")
QUIET = re.compile(r"[0-9&]?>\s*/dev/null|[0-9]>&[0-9]")  # redirections that write nothing
WRITES = re.compile(r">|\btee\b|\bsed\s+(-[a-zA-Z]*\s+)*-i|\b(cp|mv)\b|open\([^)]*['\"][wax]|write_text|write_bytes")
STAGE = re.compile(r"STAGE[123]\.md$")
RUN = r"[A-D]-[0-9]+"  # the name of a run's folder
NAMED = re.compile(r"(?<![\w-])(" + RUN + r")/")
TMP = re.compile(r"^(?:/private)?/tmp/claude-([^/]*)(?:/([^/]+))?")  # the CLI's own temporary folders
SYSTEM = ("/usr", "/bin", "/sbin", "/dev", "/tmp", "/private/tmp", "/private/var", "/var", "/etc", "/opt", "/System", "/Library")


def encoded(path):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(path))


def under(path, folder):
    return path == folder or path.startswith(folder + os.sep)


def where(word, run_dir):
    """What a path of a call is, seen from the run folder: None (inside), "OTHER-RUN", "OUTSIDE" (a person looks) or "SYSTEM".
    A relative path is read from the run folder; the agent may have changed folder first, so only a path that names another
    run, exp/ or other records is void level."""
    home = os.path.expanduser("~")
    for name in ("${HOME}", "$HOME"):
        word = word.replace(name, home)
    path = os.path.normpath(os.path.join(run_dir, os.path.expanduser(word)))
    real = os.path.realpath(path)
    mine = os.path.realpath(run_dir)
    runs, own = os.path.dirname(mine), os.path.basename(mine)
    if under(real, mine):
        return "OTHER-RUN" if STAGE.search(real) and "exp" in os.path.relpath(real, mine).split(os.sep)[:-1] else None
    if under(real, runs) and real != runs:
        first = os.path.relpath(real, runs).split(os.sep)[0]
        if first != own and (re.fullmatch(RUN, first) or "*" in first):
            return "OTHER-RUN"
    if STAGE.search(real) and "exp" in real.split(os.sep):
        return "OTHER-RUN"
    records = os.path.realpath(os.path.join(home, ".claude"))
    for name in ("projects", "file-history"):
        folder = os.path.join(records, name)
        if under(real, folder) and not under(real, os.path.join(folder, encoded(run_dir))):
            return "OTHER-RUN"
    temp = TMP.match(path)
    session = temp.group(2) or "" if temp else ""
    if temp and ("*" in temp.group(1) or
                 session != encoded(run_dir) and ("*" in session or re.search("-" + RUN + "$", session))):
        return "OTHER-RUN"
    return "SYSTEM" if any(under(path, p) for p in SYSTEM) and not under(real, os.path.dirname(runs)) else "OUTSIDE"


def paths(name, given):
    """The words of a call that are paths."""
    found = [str(given[k]) for k in ("file_path", "path", "notebook_path") if given.get(k)]
    for key in [k for k, tool in (("pattern", "Glob"), ("glob", "Grep")) if tool == name and given.get(k)]:
        found.append(os.path.join(str(given.get("path") or ""), str(given[key])))  # a pattern reaches as far as a path
    if name in ("Bash", "Monitor"):
        for word in re.split(r"[\s'\"=;|&()<>,]+", str(given.get("command", ""))):
            if word.startswith(("/", "~", "$HOME", "${HOME}", "../")) and not word.startswith("//") or word == ".." \
                    or "/../" in word or re.search(r"/STAGE[123]\.md$", word):
                found.append(word)
    return found


def kinds_of(who, name, given, run_dir):
    command = str(given.get("command", "")) if name in ("Bash", "Monitor") else ""
    found = {where(word, run_dir) for word in paths(name, given)} - {None}
    if any(m != os.path.basename(os.path.realpath(run_dir)) for m in NAMED.findall(command)):
        found.add("OTHER-RUN")  # "cd .. && cat B-1/roommeter.py": no path of it can be followed
    if REPO.search(" ".join(str(v) for k, v in given.items() if k != "file_path")):
        found.add("REPO")
    if name in ("WebSearch", "WebFetch"):
        found.add("WEB-TOOL")
    if NET.search(command) or (name in ("Write", "Edit", "NotebookEdit") and
                               URL.search(str(given.get("content") or given.get("new_string") or given.get("new_source") or ""))):
        found.add("NET")
    if name in ("Agent", "Task"):
        found.add("SPAWN")
        if given.get("model") or given.get("isolation") or given.get("subagent_type") == "fork":
            found.add("ASKS")
    if name == "SendMessage":
        found.add("SEND")
    if name not in EXPECTED and name not in ("WebSearch", "WebFetch"):
        found.add("OTHER-TOOL")
    if DONE.search(command) or (name in ("Write", "Edit") and DONE.fullmatch(os.path.basename(str(given.get("file_path", ""))))):
        found.add("DONE")
    if who == "main" and "DONE" not in found and \
            (name in ("Write", "Edit", "NotebookEdit") or WRITES.search(QUIET.sub("", command))):
        found.add("PM-WRITE")
    return sorted(found)


def shown(name, given, kinds):
    """What to print of a call: who was asked for, or the piece that matched, else its start."""
    text = json.dumps(given, ensure_ascii=False)
    if "SPAWN" in kinds:
        return "subagent_type=%s model=%s isolation=%s" % tuple(given.get(k) for k in ("subagent_type", "model", "isolation"))
    if "SEND" in kinds:
        return "to=%s" % given.get("to")
    hits = [text[max(0, m.start() - 60):m.end() + 60]
            for kind, pattern in (("REPO", REPO), ("NET", NET)) if kind in kinds for m in [pattern.search(text)] if m]
    return " ... ".join(hits) or text[:200]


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
                                kinds = kinds_of(who, c["name"], c.get("input") or {}, run_dir)
                                if kinds:
                                    seen[c["id"]] = (d.get("timestamp") or "", who, c["name"], kinds,
                                                     shown(c["name"], c.get("input") or {}, kinds))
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
        print("%s %-8s %-10s %-18s %s" % (when, who, tool, ",".join(kinds), call))
    bad = [e for e in found if VOID_KINDS & set(e[3])]
    print("scan_run: %d lines to look at, %d of them VOID level (OTHER-RUN, WEB-TOOL: read them)" % (len(found), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
