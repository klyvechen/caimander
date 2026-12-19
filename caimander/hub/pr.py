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


def show(head, path, run=subprocess.run):
    out = run(["git", "show", "%s:%s" % (head, path)], capture_output=True, check=True).stdout
    return json.loads(out.decode("utf-8"))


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
            except (ValueError, KeyError, TypeError, subprocess.CalledProcessError):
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
