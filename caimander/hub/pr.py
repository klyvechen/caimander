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


MAX_BYTES = 256 * 1024  # a workflow file is far smaller (SPEC 15.1); a bigger one is not written out to be checked


def extract(base, head, dest, run=subprocess.run):
    """Write the workflow files the head changed (not the deleted ones) under dest, exactly as they are in the head, and return
    (how many, [(path, key)] of what could not be). The pull request is data here: nothing of its tree is checked out, and
    only the names that match workflows/<id>/workflow.json are written, so a path from the pull request never leaves dest."""
    written, found = 0, []
    for status, path in changed(base, head, run):
        if status == "D" or not PATH.fullmatch(path):
            continue
        blob = run(["git", "show", "%s:%s" % (head, path)], capture_output=True, check=True).stdout
        if len(blob) > MAX_BYTES:
            found.append((path, "hub.pr_big"))
            continue
        target = os.path.join(dest, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(blob)
        written += 1
    return written, found


def extract_from_env(dest, env=None, run=subprocess.run):
    """(count, problems, error key or None) from PR_BASE and PR_HEAD."""
    env = os.environ if env is None else env
    base, head = env.get("PR_BASE", ""), env.get("PR_HEAD", "")
    if not (SHA.fullmatch(base) and SHA.fullmatch(head)):
        return 0, [], "hub.pr_env"
    try:
        count, found = extract(base, head, dest, run)
        return count, found, None
    except (OSError, subprocess.CalledProcessError):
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
