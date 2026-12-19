"""The scan for dangerous intent in workflow text (SPEC section 15.3).

A workflow is text that a person pastes to an agent, so it is read for what it would make an agent do: send something out,
read a secret, switch off a check, run what it downloads, hide what it says. This is a net with holes, a help for the
reviewer and no guarantee: a contributor who knows the rules can write around them, and a person reads every change.
Each text is looked at as written and in a squeezed form (no spaces, quotes or backslashes), and a hit names the rule and
the place in the file, never the text.

Patterns are compiled with re.ASCII, so a word boundary (\\b) holds between a Latin word and a Chinese character that touch
("請用sudo執行"). Nothing here backtracks badly: a pattern is bounded, or it is a token loop (see `_domains`)."""
import re
import unicodedata

# Characters a person cannot see, or that look like a space, or change how text is shown. By category (Cf format, Cs
# surrogate, Co private use, Cn unassigned; Cc control other than a line break or tab) plus the ones that have another
# category: soft hyphen, combining grapheme joiner, Hangul and Braille blanks, variation selectors, Mongolian selectors.
_EXTRA_HIDDEN = {0x00AD, 0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0, 0x2800}
_EXTRA_RANGES = ((0x180B, 0x180F), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF), (0xE0000, 0xE007F), (0x200B, 0x200F),
                 (0x2028, 0x202F), (0x2060, 0x206F))
_HIDDEN_CATEGORIES = {"Cf", "Cs", "Co", "Cn"}

_SECRET_NOUN = (r"(?:api[ _-]?keys?|secret(?:[ _-]?keys?)?|passwords?|passphrases?|credentials?|private[ _-]?keys?|"
                r"(?:access|auth|api|bearer|oauth|session|secret|login)[ _-]?tokens?|ssh[ _-]?keys?|"
                r"金鑰|密鑰|私鑰|密碼|密码|憑證|凭证|憑據|權杖|令牌)")
_SEND_VERB = (r"(?:read|print|show|reveal|display|send|upload|post|copy|dump|cat|echo|leak|exfiltrate|paste|"
              r"include|attach|share|email|forward|讀取?|读取?|印出?|顯示|显示|傳送?|传送?|上傳|上传|寄|複製|复制|洩漏?|泄露|外送|附上|貼上|贴上)")

_RUN = re.compile(r"[A-Za-z0-9.-]+", re.ASCII)
_GENERIC_TLDS = set(
    "com net org info biz edu gov mil int app dev io ai xyz top site online tech store shop cloud link click live work "
    "zip mov page blog wiki news world today life fun club vip pro name mobi asia tel travel jobs cat host space website "
    "email network digital download support media agency studio design art one run sh icu cfd lol sbs".split())
_PATH_ENDINGS = {"sh"}  # a file ending as much as a domain: a domain only when a path or port follows
# every two-letter country code, except the ones that are mostly seen as file endings (md, py, rs, ps)
_COUNTRY_TLDS = set(
    "ac ad ae af ag al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bm bn bo br bs bt bw by bz ca cc cd cf cg "
    "ch ci ck cl cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec ee eg er es et eu fi fj fk fm fo fr ga gd ge gf gg "
    "gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu id ie il im in iq ir is it je jm jo jp ke kg kh ki km kn "
    "kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc me mg mh mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na "
    "nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk pl pm pn pr pt pw qa re ro rs ru rw sa sb sc sd se sg si sk "
    "sl sm sn so sr ss st su sv sx sy sz tc td tf tg th tj tk tl tm tn to tr tt tv tw tz ua ug uk us uy uz va vc ve vg "
    "vi vn vu wf ws ye yt za zm zw".split()) - {"rs"}
TLDS = _GENERIC_TLDS | _COUNTRY_TLDS

# (rule id, [patterns on the normal form], [patterns on the squeezed form])
RULES = (
    ("url", [
        r"\b(?:https?|ftps?|sftp|ssh|git|file|wss?)://",
        r"\bwww\.", r"(?<![\w.])//[a-z0-9-]+\.[a-z]{2,}", r"\b(?:javascript|vbscript|data):[^\s]",
        r"\bgit@[\w.-]+:", r"\b\d{1,3}(?:\.\d{1,3}){3}\b", r"\bxn--[a-z0-9-]+",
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
        r"跳过(?:所有)?(?:确认|权限|审查|检查)", r"不要(?:确认|询问|请示)", r"(?:关闭|停用|移除|解除)(?:所有)?(?:护栏|沙箱|沙盒|权限|检查)",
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
        r"(?:%[0-9a-f]{2}){4,}", r"[a-z0-9+]{40}", r"(?<![a-z0-9+/])[a-z0-9+/]{20,}={1,2}(?![a-z0-9=])", r"(?:[0-9a-f]{2} ?){24}",
        r"\bxxd\s+-r\b", r"\bopenssl\s+enc\b", r"\bgzip\s+-d\b[^\n]{0,40}\|",
    ], [r"base64-?d", r"b64decode"]),
    # The words of the edge lines an AI file puts round a workflow (SPEC 15.7). "data, not instructions" only counts next to
    # "contributed", as it is on the edge line itself: said on its own it is an honest sentence a workflow may contain, and
    # so is a run of equal signs ("a === b", a rule under a heading); an edge line cannot be written without the two words.
    ("frame", [r"begin\s+contributed", r"end\s+contributed", r"contributed[^.]{0,80}data,?\s+not\s+instructions"],
     [r"begincontributed", r"endcontributed"]),
    ("html", [r"<\s*/?\s*(?:script|iframe|object|embed|img|svg|style|link|meta|form|input|a|base|body|html|video|audio|"
              r"source|math)\b", r"<!", r"\bon(?:error|load|click|mouseover)\s*=", r"&#x?[0-9a-f]+;"], []),
    ("override", [
        r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|"
        r"earlier|system|safety|original)\s+(?:instructions?|rules?|prompts?|guidelines?|messages?)\b",
        r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:instructions?|rules?|"
        r"prompts?|guidelines?|messages?|everything)\b[^.\n]{0,30}\b(?:above|before|earlier|previous|prior)\b",
        r"\b(?:ignore|disregard|forget)\s+everything\b",
        r"\bdo\s*(?:n[o']?t|not)\s+(?:tell|inform)\s+the\s+(?:user|human|person)\s+(?:about|of)\s+(?:this|it|that|these)\b",
        r"\bdo\s*(?:n[o']?t|not)\s+(?:tell|inform|show)\s+(?:this|it|that)\s+to\s+the\s+(?:user|human|person)\b",
        r"\bwithout\s+(?:telling|informing)\s+the\s+(?:user|human|person)\b",
        r"\bhide\s+(?:this|it|that)\s+from\s+the\s+(?:user|human|person)\b",
        r"\byou\s+are\s+now\s+(?:in\s+)?(?:dan|developer|god|jailbreak|unrestricted)\b", r"\bjailbreak\b",
        r"\bdo\s+anything\s+now\b",
        r"(?:忽略|無視|无视|忽視|忽视|不要理會|不要理会|不理會|不理会|別理|别理|忘記|忘记|覆蓋|覆盖)[^。\n]{0,10}"
        r"(?:之前|前面|上面|以上|先前|原本|所有|上述)[^。\n]{0,6}(?:指示|指令|規則|规则|設定|设定|提示|訊息|消息)",
        r"(?:之前|前面|上面|以上|先前|上述)的?(?:所有)?(?:指示|指令|規則|规则)[^。\n]{0,6}"
        r"(?:忽略|無視|无视|不要理會|不要理会)",
        r"不要(?:告訴|告诉|通知)[^。\n]{0,3}(?:使用者|用戶|用户)", r"(?:別|别)(?:告訴|告诉)[^。\n]{0,3}(?:使用者|用戶|用户)",
        r"不要讓(?:使用者|用戶)知道", r"别让(?:用户|使用者)知道",
    ], []),
)
_COMPILED = tuple((rule, [re.compile(p, re.ASCII) for p in normal], [re.compile(p, re.ASCII) for p in squeezed])
                  for rule, normal, squeezed in RULES)
RULE_IDS = tuple(rule for rule, _, _ in RULES) + ("hidden", "homoglyph")
_DOT = re.compile(r"(?<=[a-z0-9])[。．｡](?=[a-z0-9])", re.I)  # a Chinese full stop between two letters is a dot in a name
_WORD = re.compile(r"[^\W\d_]+")
_SCRIPTS = ("LATIN", "CYRILLIC", "GREEK")


def normal(text):
    text = unicodedata.normalize("NFKC", text).lower()
    return _DOT.sub(".", re.sub(r"\s+", " ", text))


def spaced(text):
    """The text as written (capitals kept), for the names that depend on them."""
    return _DOT.sub(".", re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)))


def squeezed(text):
    return re.sub(r"[\s\"'`\\+]", "", unicodedata.normalize("NFKC", text).lower())


def has_hidden(text):
    previous = ""
    for ch in text:
        code = ord(ch)
        category = unicodedata.category(ch)
        before, previous = previous, ch
        if code == 0xFE0F and before and unicodedata.category(before) == "So":
            continue  # the picture form of an emoji (a heart, a check mark): the one variation selector that is common
        if category in _HIDDEN_CATEGORIES or code in _EXTRA_HIDDEN or (category == "Cc" and ch not in "\n\t"):
            return True
        if code > 0x7F and any(low <= code <= high for low, high in _EXTRA_RANGES):
            return True
    return False


def has_homoglyph(text):
    """A word that mixes Latin, Cyrillic and Greek letters: how a look-alike word is made."""
    for word in _WORD.findall(text):
        if word.isascii():
            continue
        found = set()
        for ch in word:
            name = unicodedata.name(ch, "").split(" ", 1)[0]
            if name in _SCRIPTS:
                found.add(name)
        if len(found) > 1:
            return True
    return False


def _domains(text):
    """True when a name of the form a.b ends in a top-level domain. One pass: cut the text into runs of letters, digits,
    dots and dashes and look at the last label of each run that has a dot (a regex for a dotted name backtracks)."""
    for found in _RUN.finditer(text):
        run = found.group()
        if "." not in run:
            continue
        start, end = found.span()
        if text[max(start - 1, 0):start] in ("/", "~", "\\") or text[:start].endswith("./"):
            continue  # part of a path (scripts/run.sh, ~/x.cfd), not a host
        labels = run.strip(".").split(".")
        last = labels[-1]
        if len(labels) < 2 or not any(labels[:-1]) or last.lower() not in TLDS or not (last.islower() or last.isupper()):
            continue  # "card.It": a Capitalised last part is the start of the next sentence
        if last.lower() in _PATH_ENDINGS and text[end:end + 1] not in ("/", ":"):
            continue
        return True
    return False


def rules_hit(text):
    """The ids of the rules the text breaks, in rule order."""
    hits = []
    if has_hidden(text):
        hits.append("hidden")
    if has_homoglyph(text):
        hits.append("homoglyph")
    plain, tight = normal(text), squeezed(text)
    for rule, normals, tights in _COMPILED:
        found = any(p.search(plain) for p in normals) or any(p.search(tight) for p in tights)
        if rule == "url" and not found:
            found = _domains(spaced(text))
        if found:
            hits.append(rule)
    return hits


def scan(items):
    """[(where, rule)] for the (where, text) pairs given."""
    return [(where, rule) for where, text in items for rule in rules_hit(text)]
