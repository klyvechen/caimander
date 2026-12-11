"""Scan commits about to be pushed. Prints only where something was found, never what."""
import math
import os
import re
import shutil
import subprocess
import sys

WORDS_FILE = "~/.config/caimander/private-words.txt"
NOREPLY = "@users.noreply.github.com"
PATTERNS = [
    ("家目錄路徑", re.compile(r"/(Users|home)/[A-Za-z0-9._-]+")),
    ("金鑰", re.compile(r"(?<![A-Za-z0-9])(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
                        r"|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})|-{5}BEGIN")),
]
# shortcut: needs upper+lower+digit and high entropy, so pure-hex keys pass; gitleaks covers more.
LONG = re.compile(r"[A-Za-z0-9+_=-]{32,}")


def random_looking(s):
    if not (re.search("[a-z]", s) and re.search("[A-Z]", s) and re.search("[0-9]", s)):
        return False
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s)) > 4.2


def reasons(line, words):
    found = [label for label, pattern in PATTERNS if pattern.search(line)]
    if any(random_looking(m) for m in LONG.findall(line)):
        found.append("高熵字串")
    lowered = line.casefold()
    if any(w in lowered for w in words):
        found.append("私人字詞")
    return found


def load_words():
    try:
        with open(os.path.expanduser(WORDS_FILE), encoding="utf-8") as f:
            lines = [line.strip() for line in f]
    except FileNotFoundError:
        print("precheck: 沒有私人字詞清單（%s），只檢查其他項目" % WORDS_FILE, file=sys.stderr)
        return []
    return [w.casefold() for w in lines if w and not w.startswith("#")]


def git(*args):
    out = subprocess.run(["git", "--no-replace-objects", "-c", "core.quotepath=false", *args],
                         check=True, stdout=subprocess.PIPE).stdout
    return out.decode("utf-8", "replace")


def pushed(remote, stdin):
    """Return (commits, annotated tag objects) that the push would publish."""
    commits, tags = {}, []
    # The remote name narrows what counts as already published; unknown name or URL: all of it is new.
    known = "--remotes=%s" % remote if remote else "--remotes"
    if stdin is None:
        return git("rev-list", "HEAD", "--not", "--remotes").split(), tags
    for line in stdin.splitlines():
        _, local, _, old = line.split()
        if set(local) == {"0"}:
            continue  # deleting a remote ref
        if git("cat-file", "-t", local).strip() == "tag":
            tags.append(local)
        rng = [local, "--not", known] if set(old) == {"0"} else ["%s..%s" % (old, local)]
        commits.update(dict.fromkeys(git("rev-list", *rng).split()))
    return list(commits), tags


def scan_commit(sha, words):
    short, hits = sha[:10], []
    author, committer, message = git("show", "-s", "--format=%ae%n%ce%n%an%n%cn%n%B", sha).split("\n", 2)
    for who, email in (("作者", author), ("提交者", committer)):
        if not email.endswith(NOREPLY):
            hits.append("%s: %s信箱不是 noreply" % (short, who))
    for n, line in enumerate(message.split("\n"), 1):
        hits += ["%s: 作者名稱與提交訊息第 %d 行: %s" % (short, n, r) for r in reasons(line, words)]

    show = ["show", "--format=", "--no-renames", "--diff-merges=first-parent", "--no-color"]
    for name in git(*show, "--name-only", sha).splitlines():
        hits += ["%s: 有一個檔名: %s" % (short, r) for r in reasons(name, words)]

    path, number, in_hunk = "?", 0, False
    diff = git(*show, "-p", "-U0", "--text", "--no-ext-diff", "--no-textconv",
               "--src-prefix=a/", "--dst-prefix=b/", sha)
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            number, in_hunk = int(re.search(r"\+(\d+)", line).group(1)), True
        elif not in_hunk and line.startswith("+++ "):
            path = line[6:].rstrip("\t")
        elif in_hunk and line.startswith("+"):
            for reason in reasons(line[1:], words):
                shown = "<檔名命中>" if reasons(path, words) else path
                hits.append("%s %s:%d: %s" % (short, shown, number, reason))
            number += 1
    return hits


def main(argv):
    words = load_words()
    stdin = None if sys.stdin.isatty() else sys.stdin.read()
    commits, tags = pushed(argv[0] if argv else "", stdin or None)
    hits = []
    for sha in commits:
        hits += scan_commit(sha, words)
    for tag in tags:
        body = git("cat-file", "tag", tag)
        tagger = re.search(r"^tagger .*<(.*)>", body, re.M)
        if not tagger or not tagger.group(1).endswith(NOREPLY):
            hits.append("tag %s: 建立者信箱不是 noreply" % tag[:10])
        message = body.split("\n\n", 1)[-1]
        hits += ["tag %s: %s" % (tag[:10], r) for r in reasons(message, words)]
    if commits and shutil.which("gitleaks"):
        leaks = subprocess.run(["gitleaks", "detect", "--no-banner", "--redact",
                                "--log-opts=--no-walk " + " ".join(commits)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if leaks.returncode:
            hits.append("gitleaks 有發現，請自己跑 gitleaks detect --redact")
    for hit in dict.fromkeys(hits):
        print("precheck: " + hit, file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
