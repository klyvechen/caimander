"""The pull-request rule of the hub (CONTRIBUTING.md): a contribution changes workflows/<id>/workflow.json and nothing else,
and its author is the one who sent it. Run by CI as `caimander hub pr-check`; the values come from the environment, never
from a command line a pull request could shape. The repository's owner is trusted and is not checked."""
import json
import os
import re
import subprocess

PATH = re.compile(r"workflows/([a-z0-9][a-z0-9-]{0,47})/workflow\.json")
SHA = re.compile(r"[0-9a-f]{40}")


def changed(base, head, run=subprocess.run):
    """[(status, path)] of the files the head changed since it left the base (three dots: what main did meanwhile is not the
    pull request's doing); names only, no content is read."""
    out = run(["git", "diff", "--name-status", "--no-renames", "-z", base + "..." + head], capture_output=True, check=True).stdout
    parts = out.decode("utf-8", "replace").split("\0")
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]


def blob(ref, run=subprocess.run):
    """The bytes of `commit:path`, after looking at its size: a file bigger than a workflow file can be is never read."""
    size = int(run(["git", "cat-file", "-s", ref], capture_output=True, check=True).stdout.decode("ascii").strip())
    if size > MAX_BYTES:
        raise ValueError("too big")
    return run(["git", "cat-file", "blob", ref], capture_output=True, check=True).stdout


def show(head, path, run=subprocess.run):
    return json.loads(blob("%s:%s" % (head, path), run).decode("utf-8"))


MAX_BYTES = 256 * 1024  # a workflow file is far smaller (SPEC 15.1); a bigger one is not written out to be checked


MAX_FILES = 2000      # entries under workflows/ in the head commit; more is refused rather than walked


def tree(head, run=subprocess.run):
    """[(mode, type, object id, size or None, path)] of everything under workflows/ in the head commit, from git's own
    listing (nothing is checked out and nothing is followed)."""
    out = run(["git", "ls-tree", "-r", "-l", "-z", "--full-tree", head, "--", "workflows"], capture_output=True, check=True).stdout
    entries = []
    for item in out.decode("utf-8", "replace").split("\0"):
        if not item:
            continue
        meta, _, path = item.partition("\t")
        parts = meta.split()
        if len(parts) != 4:
            raise ValueError("ls-tree")
        entries.append((parts[0], parts[1], parts[2], None if parts[3] == "-" else int(parts[3]), path))
    return entries


def extract(head, dest, run=subprocess.run):
    """Rebuild the whole workflows/ folder of the head commit under dest/workflows, as data, and return (how many files,
    [(path, i18n key)] of what is wrong). Only workflows/<id>/workflow.json written as a plain file (mode 100644) is taken:
    a symbolic link, a submodule, an executable file, a file of any other name, a folder where a file should be (so a file
    below it), a file too big to be a workflow, or too many entries is reported by its place and nothing of it is written."""
    entries = tree(head, run)
    if len(entries) > MAX_FILES:
        return 0, [("workflows", "hub.pr_too_many")]
    written, found = 0, []
    for mode, kind, oid, size, path in entries:
        if mode != "100644" or kind != "blob":
            found.append((path, "hub.pr_not_plain"))
        elif not PATH.fullmatch(path):
            found.append((path, "hub.pr_stray"))
        elif size is None or size > MAX_BYTES:
            found.append((path, "hub.pr_big"))
        else:
            target = os.path.join(dest, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(run(["git", "cat-file", "blob", oid], capture_output=True, check=True).stdout)
            written += 1
    return written, found


def extract_from_env(dest, env=None, run=subprocess.run):
    """(count, problems, error key or None) from PR_HEAD. The files land in dest/workflows/<id>/workflow.json."""
    env = os.environ if env is None else env
    head = env.get("PR_HEAD", "")
    if not SHA.fullmatch(head):
        return 0, [], "hub.pr_env"
    try:
        count, found = extract(head, dest, run)
        return count, found, None
    except (OSError, ValueError, subprocess.CalledProcessError):
        return 0, [], "hub.pr_env"


def problems(files, author, owner, head, show_file=show):
    """[(path, key)] where key is an i18n key: what a contribution of `author` breaks."""
    found = []
    if author.lower() == owner.lower():
        return found
    contribution = any(PATH.fullmatch(path) for _, path in files)
    if not contribution:
        return found
    for status, path in files:
        if not PATH.fullmatch(path):
            found.append((path, "hub.pr_other_file"))
        elif status != "D":
            try:
                data = show_file(head, path)
                names = [data["author"]] + list(data.get("contributors", []))
            except (ValueError, KeyError, TypeError, RecursionError, subprocess.CalledProcessError):   # too big, not JSON, or nested too deep
                found.append((path, "hub.pr_unreadable"))
                continue
            if not any(isinstance(n, str) and n.lower() == author.lower() for n in names):
                found.append((path, "hub.pr_author"))
    return found


def run_from_env(env=None, run=subprocess.run):
    """(problems, error key or None) from PR_BASE, PR_HEAD (commit ids), PR_AUTHOR and PR_OWNER."""
    env = os.environ if env is None else env
    base, head, author, owner = (env.get(k, "") for k in ("PR_BASE", "PR_HEAD", "PR_AUTHOR", "PR_OWNER"))
    if not (SHA.fullmatch(base) and SHA.fullmatch(head) and author and owner):
        return [], "hub.pr_env"
    try:
        files = changed(base, head, run)
        return problems(files, author, owner, head, lambda h, p: show(h, p, run)), None
    except (OSError, subprocess.CalledProcessError):
        return [], "hub.pr_env"
