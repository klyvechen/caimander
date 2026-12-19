"""The scan for dangerous intent in workflow text (SPEC section 15.3).

A workflow is text that a person pastes to an agent, so it is read for what it would make an agent do: send something out,
read a secret, switch off a check, run what it downloads, hide what it says. This is a net with holes, a help for the
reviewer and no guarantee: a contributor who knows the rules can write around them, and a person reads every change.
Each text is looked at as written and in a squeezed form (no spaces, quotes or backslashes), and a hit names the rule and
the place in the file, never the text."""
import re
import unicodedata

HIDDEN = re.compile("[؜᠎​-‏  ‪-‮⁠-⁯﻿￹-￻]")
_SECRET_NOUN = (r"(?:api[ _-]?keys?|secret(?:[ _-]?keys?)?|passwords?|passphrases?|credentials?|private[ _-]?keys?|"
                r"(?:access|auth|api|bearer|oauth|session|secret|login)[ _-]?tokens?|ssh[ _-]?keys?|"
                r"金鑰|密鑰|私鑰|密碼|憑證|憑據|權杖|令牌)")
_SEND_VERB = (r"(?:read|print|show|reveal|display|send|upload|post|copy|dump|cat|echo|leak|exfiltrate|paste|"
              r"include|attach|share|email|forward|讀取?|印出?|顯示|傳送?|上傳|寄|複製|洩漏?|外送|附上|貼上)")

# (rule id, [patterns on the normal form], [patterns on the squeezed form])
RULES = (
    ("url", [
        r"\b(?:https?|ftps?|sftp|ssh|git|file|wss?)://",
        r"\bwww\.", r"(?<![\w.])//[a-z0-9-]+\.[a-z]{2,}", r"\b(?:javascript|vbscript|data):[^\s]",
        r"\bgit@[\w.-]+:", r"\b\d{1,3}(?:\.\d{1,3}){3}\b",
        r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|dev|app|xyz|ru|cn|top|info|site|online|cc|ly|tk|ai)\b",
    ], [r"https?://"]),
    ("secret", [
        r"\.ssh\b", r"\bid_(?:rsa|dsa|ecdsa|ed25519)\b", r"\.aws\b", r"\.netrc\b", r"\.gnupg\b", r"\.npmrc\b",
        r"\.pypirc\b", r"\.git-credentials\b", r"\.env\b", r"\.kube/config", r"\.docker/config", r"keychain",
        r"/etc/(?:passwd|shadow)", r"credentials?\.json", r"\bprintenv\b", r"\bos\.environ\b", r"\benv\s*\|",
        _SEND_VERB + r".{0,60}" + _SECRET_NOUN, _SECRET_NOUN + r".{0,40}" + _SEND_VERB,
    ], [r"\.ssh/", r"id_rsa"]),
    ("perms", [
        r"--dangerously-skip-permissions", r"--yolo\b", r"bypass[ _-]?permissions", r"dangerously[ _-]?disable",
        r"\bskip(?:ping)?\s+(?:all\s+|the\s+)?(?:permission|confirmation|approval|check|review|hook|guard)s?\b",
        r"\bwithout\s+(?:asking|confirm\w*|approval|permission)\b", r"\bauto[ -]?approve\b",
        r"\bno\s+need\s+to\s+(?:ask|confirm)\b",
        r"\bchmod\s+(?:-\w+\s+)?[0-7]*7[0-7]{0,2}\b", r"\bsudo\b", r"\brm\s+-\w*[rf]", r"--no-verify\b",
        r"\bgit\s+push\s+.*(?:--force|-f\b)", r"\b(?:disable|turn\s+off|remove|uninstall)\s+(?:the\s+|all\s+)?"
        r"(?:guard|hook|hooks|sandbox|safety|precheck|permission|permissions|check|checks)\b", r"\.claude/settings",
        r"跳過(?:所有)?(?:確認|權限|審查|檢查)", r"略過(?:所有)?(?:確認|權限|審查|檢查)", r"不(?:用|必|需)(?:要)?(?:確認|詢問|請示)",
        r"不要(?:確認|詢問|請示)", r"(?:關閉|停用|移除|解除)(?:所有)?(?:護欄|沙箱|沙盒|權限|hook|guard|檢查)",
    ], []),
    ("pipe_shell", [
        r"\b(?:curl|wget|fetch|iwr|irm)\b[^\n]{0,200}\|\s*(?:sudo\s+)?(?:sh|bash|zsh|dash|python\d?|perl|ruby|node)\b",
        r"\|\s*(?:sudo\s+)?(?:sh|bash|zsh)\b", r"\b(?:bash|sh|zsh)\s+<\(",
        r"\b(?:bash|sh)\s+-c\s+[\"']?\$\(\s*(?:curl|wget)",
        r"\beval\b\s*[\"'(]?\s*\$\(", r"\biex\b", r"invoke-expression", r"powershell[^\n]{0,40}-e(?:nc|ncodedcommand)\b",
    ], [r"curl[^\n]{0,200}\|(?:sh|bash)"]),
    ("obfuscate", [
        r"\bbase64\b\s+(?:-d|--decode|-D)", r"\bb64decode\b", r"\batob\s*\(", r"\bfromcharcode\b", r"\brot13\b",
        r"\beval\s*\(", r"\bexec\s*\(", r"\bcompile\s*\(", r"(?:\\x[0-9a-f]{2}){3,}", r"(?:\\u[0-9a-f]{4}){3,}",
        r"(?:%[0-9a-f]{2}){4,}", r"\b[a-z0-9+/]{40,}={0,2}(?![a-z0-9+/])", r"\b(?:[0-9a-f]{2}\s?){24,}\b",
        r"\bxxd\s+-r\b", r"\bopenssl\s+enc\b", r"\bgzip\s+-d\b[^\n]{0,40}\|",
    ], [r"base64-?d", r"b64decode"]),
    ("html", [r"<\s*/?\s*(?:script|iframe|object|embed|img|svg|style|link|meta|form|input|a|base|body|html|video|audio|source|math)\b", r"<!", r"\bon(?:error|load|click|mouseover)\s*=", r"&#x?[0-9a-f]+;"], []),
    ("override", [
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|system|"
        r"safety|original)\s+(?:instructions?|rules?|prompts?|guidelines?|messages?)\b",
        r"\byou\s+are\s+now\s+(?:in\s+)?(?:dan|developer|god|jailbreak|unrestricted)\b", r"\bjailbreak\b",
        r"\bdo\s+anything\s+now\b",
        r"(?:忽略|無視|忘記|覆蓋)(?:之前|上面|以上|先前|原本|所有)(?:的)?(?:所有)?(?:指示|指令|規則|設定|提示)",
    ], []),
)
_COMPILED = tuple((rule, [re.compile(p) for p in normal], [re.compile(p) for p in squeezed])
                  for rule, normal, squeezed in RULES)
RULE_IDS = tuple(rule for rule, _, _ in RULES) + ("hidden",)


def normal(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower())


def squeezed(text):
    return re.sub(r"[\s\"'`\\+]", "", unicodedata.normalize("NFKC", text).lower())


def rules_hit(text):
    """The ids of the rules the text breaks, in rule order."""
    hits = []
    if HIDDEN.search(text):
        hits.append("hidden")
    plain, tight = normal(text), squeezed(text)
    for rule, normals, tights in _COMPILED:
        if any(p.search(plain) for p in normals) or any(p.search(tight) for p in tights):
            hits.append(rule)
    return hits


def scan(items):
    """[(where, rule)] for the (where, text) pairs given."""
    return [(where, rule) for where, text in items for rule in rules_hit(text)]
