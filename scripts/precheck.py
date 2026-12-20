"""Scan commits about to be pushed. Prints only where something was found, never what."""
import math
import os
import re
import shutil
import subprocess
import sys

WORDS_FILE = "~/.config/caimander/private-words.txt"
NOREPLY = "@users.noreply.github.com"
FILE_EXTENSIONS = ("png", "jpg", "jpeg", "gif", "svg", "webp", "ico", "avif")
PATTERNS = [
    ("家目錄路徑", re.compile(r"/(Users|home)/[A-Za-z0-9._-]+")),
    ("金鑰", re.compile(r"(?<![A-Za-z0-9])(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
                        r"|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})|-{5}BEGIN")),
    # Made-up data only (docs/experiments): nothing shaped like a person's ID number, mobile number or street address.
    ("身分證字號格式", re.compile(r"(?<![A-Za-z0-9])[A-Z][12][0-9]{8}(?![0-9])")),
    ("手機號碼格式", re.compile(r"(?<![0-9])09[0-9]{2}[- ]?[0-9]{3}[- ]?[0-9]{3}(?![0-9])")),
    ("地址格式", re.compile(r"[縣市][^\s]{0,8}[路街][0-9]+號|[0-9]+號[0-9]*樓|[0-9]+巷[0-9]*弄")),
    ("JWT", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}")),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
# shortcut: needs upper+lower+digit and high entropy, so pure-hex keys pass; gitleaks covers more.
LONG = re.compile(r"[A-Za-z0-9+_=-]{32,}")


def random_looking(s):
    if not (re.search("[a-z]", s) and re.search("[A-Z]", s) and re.search("[0-9]", s)):
        return False
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s)) > 4.2


def private_address(match):
    """Any address but GitHub noreply, Anthropic's co-author line and the reserved example domains."""
    address, domain = match.group().lower(), match.group(1).lower()
    if domain.rsplit(".", 1)[-1] in FILE_EXTENSIONS:  # icon@2x.png is a file name, not an address
        return False
    return not (domain in ("users.noreply.github.com", "example.com", "example.org")
                or domain.endswith((".example.com", ".example.org"))
                or address == "noreply@anthropic.com")


def reasons(line, words):
    found = [label for label, pattern in PATTERNS if pattern.search(line)]
    if any(random_looking(m) for m in LONG.findall(line)):
        found.append("高熵字串")
    if any(private_address(m) for m in EMAIL.finditer(line)):
        found.append("email")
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
    """Return (commits, annotated tag objects, ref names) that the push would publish."""
    commits, tags, refs = {}, [], []
    # The remote name narrows what counts as already published; unknown name or URL: all of it is new.
    known = "--remotes=%s" % remote if remote else "--remotes"
    if stdin is None:
        branch = git("rev-parse", "--abbrev-ref", "HEAD").strip()
        return git("rev-list", "HEAD", "--not", "--remotes").split(), tags, [branch]
    for line in stdin.splitlines():
        _, local, ref, old = line.split()
        if set(local) == {"0"}:
            continue  # deleting a remote ref
        refs.append(ref)
        if git("cat-file", "-t", local).strip() == "tag":
            tags.append(local)
        rng = [local, "--not", known] if set(old) == {"0"} else ["%s..%s" % (old, local)]
        commits.update(dict.fromkeys(git("rev-list", *rng).split()))
    return list(commits), tags, refs


def scan_commit(sha, words):
    short, hits = sha[:10], []
    author, committer, message = git("show", "-s", "--format=%ae%n%ce%n%an%n%cn%n%B", sha).split("\n", 2)
    for who, email in (("作者", author), ("提交者", committer)):
        if not email.endswith(NOREPLY):
            hits.append("%s: %s信箱不是 noreply" % (short, who))
    for n, line in enumerate(message.split("\n"), 1):
        hits += ["%s: 作者名稱與提交訊息第 %d 行: %s" % (short, n, r) for r in reasons(line, words)]

    # A merge only publishes what is new against every parent; the rest arrived with one of them.
    parents = git("rev-list", "--parents", "-n1", sha).split()[1:]
    diffs = ([["diff", parent, sha] for parent in parents] if len(parents) > 1
             else [["show", "--format=", sha]])
    names, lines = (set.intersection(*sets) for sets in zip(*map(changes, diffs)))
    for name in sorted(names):
        hits += ["%s: 有一個檔名: %s" % (short, r) for r in reasons(name, words)]
    for path, number, text in sorted(lines):
        for reason in reasons(text, words):
            shown = "<檔名命中>" if reasons(path, words) else path
            hits.append("%s %s:%d: %s" % (short, shown, number, reason))
    return hits


def changes(command):
    """(file names, added lines as (path, line number, text)) of one diff."""
    command = command[:1] + ["--no-renames", "--no-color"] + command[1:]
    names = set(git(command[0], "--name-only", *command[1:]).splitlines())
    lines, path, number, in_hunk = set(), "?", 0, False
    diff = git(command[0], "-p", "-U0", "--text", "--no-ext-diff", "--no-textconv",
               "--src-prefix=a/", "--dst-prefix=b/", *command[1:])
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            number, in_hunk = int(re.search(r"\+(\d+)", line).group(1)), True
        elif not in_hunk and line.startswith("+++ "):
            path = line[6:].rstrip("\t")
        elif in_hunk and line.startswith("+"):
            lines.add((path, number, line[1:]))
            number += 1
    return names, lines


REQUIREMENTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub_service", "requirements.txt")
PIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?==[A-Za-z0-9.+!_-]+")
HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}")


def pin_problems(path=REQUIREMENTS):
    """The service's packages are pinned (plan Q12): each requirement is `name==version` with only `--hash=sha256:<64 hex>` after it.
    Names the line, never prints it. A missing file is not a problem (no service yet)."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().replace("\\\n", " ").splitlines()
    except OSError:
        return []
    found = []
    for number, line in enumerate(lines, 1):
        line = re.sub(r"(^|\s)#.*", "", line).strip()
        if not line:
            continue
        pin, _, rest = line.partition(" ")
        hashes = rest.split()
        if not PIN.fullmatch(pin) or not hashes or not all(HASH.fullmatch(h) for h in hashes):
            found.append("hub_service/requirements.txt 第 %d 行：不是「名稱==版本」加 --hash=sha256:… 的固定寫法" % number)
    return found


def main(argv):
    words = load_words()
    stdin = None if sys.stdin.isatty() else sys.stdin.read()
    commits, tags, refs = pushed(argv[0] if argv else "", stdin or None)
    hits = []
    for ref in refs:  # annotated and lightweight tags arrive here by name too
        hits += ["有一個分支或 tag 名稱: %s" % r for r in reasons(ref, words)]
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
    hits += pin_problems()
    for hit in dict.fromkeys(hits):
        print("precheck: " + hit, file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
