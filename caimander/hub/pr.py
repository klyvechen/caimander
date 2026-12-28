"""The pull-request rule of the hub (CONTRIBUTING.md): a contribution changes workflows/<id>/workflow.json and nothing else,
and its author is the one who sent it. Run by CI as `caimander hub pr-check`; the values come from the environment, never
from a command line a pull request could shape. The repository's owner is trusted and is not checked."""
import hashlib
import json
import os
import re
import subprocess

from . import schema

PATH = re.compile(r"workflows/([a-z0-9][a-z0-9-]{0,47})/workflow\.json")
SHA = re.compile(r"[0-9a-f]{40}")
APP_FILE = os.path.join("hub", "app.json")   # {"bot_user_id": null}: only the owner can change it (CODEOWNERS); blank means there is no App
HASH_LINE = re.compile(r"(?im)^content-sha256:[ \t]*([0-9a-f]{64})[ \t]*\r?$")


class Unmergeable(ValueError):
    """What the merge would change cannot be told for sure."""


def merged_tree(base, head, run=subprocess.run):
    """The tree that merging head into base gives. Unmergeable unless there is exactly one common starting point and git (2.38
    or newer) merges cleanly: with two starting points a difference "since the branch left" can show one added file while the
    merge deletes or takes back content of base. Never falls back to that difference. A commit that is not there raises
    CalledProcessError."""
    points = run(["git", "merge-base", "--all", base, head], capture_output=True, check=True).stdout.split()
    if len(points) != 1:
        raise Unmergeable("merge bases")
    try:
        out = run(["git", "merge-tree", "--write-tree", base, head], capture_output=True, check=True).stdout
    except subprocess.CalledProcessError:                  # a conflict, or a git without --write-tree
        raise Unmergeable("merge")
    tree_id = out.decode("ascii", "replace").split("\n", 1)[0].strip()
    if not SHA.fullmatch(tree_id):
        raise Unmergeable("merge")
    return tree_id


def changed(base, head, run=subprocess.run):
    """[(status, path)] of what merging head into base would change there; names only, no content is read."""
    out = run(["git", "diff", "--name-status", "--no-renames", "-z", base, merged_tree(base, head, run)], capture_output=True,
              check=True).stdout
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


KEPT = ("workflows/LICENSE", "workflows/README.md")   # the repository's own files there: passed over, never written out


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
        elif path in KEPT:
            continue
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


def bot_user_id(path=APP_FILE):
    """The numeric id of the hub App's **bot user** (the user named `<App name>[bot]`, not the App id of the settings page)
    from the repository file; None when blank. ValueError when the file is not what it should be (not JSON, a key twice, a
    value that is not a positive whole number): the check then fails instead of guessing. The file is read from the base
    checkout, never from a pull request."""
    try:
        with open(path, encoding="utf-8") as f:
            value = schema.loads_strict(f.read())["bot_user_id"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(path)
    if value is None:
        return None
    if type(value) is not int or not 0 < value < 10 ** 15:
        raise ValueError(path)
    return value


def app_problems(files, head, body, read=None, run=subprocess.run):
    """What a pull request of the App breaks (ADR 0002 section 3): exactly one changed file, workflows/<id>/workflow.json,
    added or modified, and one `Content-SHA256:` line in the pull request text equal to the SHA-256 of that file in the head.
    The author of the file is the backend's job, so the author rule of problems() is not applied."""
    if len(files) != 1:
        return [("(pull request)", "hub.pr_app_one")]
    status, path = files[0]
    if status not in ("A", "M") or not PATH.fullmatch(path):
        return [(path, "hub.pr_app_path")]
    found = HASH_LINE.findall(body or "")
    if len(found) != 1:
        return [(path, "hub.pr_hash_missing")]
    try:
        content = blob("%s:%s" % (head, path), run)       # its size is looked at first: a file too big for a workflow is never read
    except ValueError:
        return [(path, "hub.pr_unreadable")]
    if hashlib.sha256(content).hexdigest() != found[0].lower():
        return [(path, "hub.pr_hash_differs")]
    return []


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


def run_from_env(env=None, run=subprocess.run, app_file=APP_FILE):
    """(problems, error key or None) from PR_BASE, PR_HEAD (commit ids), PR_AUTHOR, PR_OWNER, and for the App's own pull
    requests PR_AUTHOR_ID (the sender's numeric id), PR_AUTHOR_TYPE ("Bot" for the App) and PR_BODY."""
    env = os.environ if env is None else env
    base, head, author, owner = (env.get(k, "") for k in ("PR_BASE", "PR_HEAD", "PR_AUTHOR", "PR_OWNER"))
    if not (SHA.fullmatch(base) and SHA.fullmatch(head) and author and owner):
        return [], "hub.pr_env"
    try:
        app = bot_user_id(app_file)
    except ValueError:
        return [], "hub.pr_app_file"
    if author.lower() == owner.lower():                       # not judged, so nothing of it needs to be worked out
        return [], None
    try:
        files = changed(base, head, run)
        sender = env.get("PR_AUTHOR_ID", "")
        # the numeric id of a user whose type is Bot: never the login, and not a person who happens to have the same number
        if app is not None and env.get("PR_AUTHOR_TYPE") == "Bot" and re.fullmatch(r"[0-9]{1,15}", sender) and int(sender) == app:
            return app_problems(files, head, env.get("PR_BODY", ""), run=run), None
        return problems(files, author, owner, head, lambda h, p: show(h, p, run)), None
    except Unmergeable:
        return [("(pull request)", "hub.pr_merge")], None
    except (OSError, subprocess.CalledProcessError):
        return [], "hub.pr_env"
