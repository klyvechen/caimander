"""The Simplified Chinese pages under zh-hans/, made from the Traditional ones under zh/ (SPEC section 15.10), and the
language switch of the three.

Only text is converted: text between tags and the listed fields (title, descriptions, alt, aria-label, the text fields of
JSON-LD), and a <code> or <pre> marked data-prose (words to read and copy, not a command). Code, addresses, ids, what a page marks lang="zh-Hant" and the pieces of a board stay. A source text quoted as it
was written is marked between KEEP and END where it enters a page: no other language sees those two characters."""
import json
import re

from .. import zhhans

KEEP, END = "", ""
MARKS = re.compile("[]")
KEPT = re.compile("([^]*)")
REPORT = "https://github.com/klyvechen/caimander/issues/new"
FOLDER = {"en": "", "zh-Hant": "zh/", "zh-Hans": "zh-hans/"}
NAMES = (("en", "English"), ("zh-Hant", "繁體中文"), ("zh-Hans", "简体中文"))
SWITCH_LABEL = {"en": "Language", "zh-Hant": "語言", "zh-Hans": "语言"}
SWITCH = re.compile(r'<a class="lang"[^>]*>[^<]*</a>|<div class="langs"[^>]*>.*?</div>', re.S)
HANT_LINK = re.compile(r'<link rel="alternate" hreflang="zh-Hant" href="([^"]*)">')
TOKEN = re.compile(r"(<!--.*?-->|<[^>]*>)", re.S)
TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)")
ATTR = re.compile(r'([a-zA-Z-]+)="([^"]*)"')
INLINE = {"a", "abbr", "b", "em", "i", "mark", "small", "span", "strong", "sub", "sup", "time", "wbr"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
TEXT_ATTRS = {"alt", "title", "aria-label", "data-note"}
META = {"description", "og:title", "og:description", "og:image:alt", "og:site_name"}
BOARDS = ("xq", "xq-defs")
LD_TEXT = {"name", "description", "headline", "text"}


def strip(text):
    return MARKS.sub("", text)


def switch(page, rel, lang):
    """The page at `rel` of the language `lang` (its place inside that language's folder) with the three-way switch and the
    hreflang of the Simplified page."""
    here = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
    up = "../" * (rel.count("/") + bool(FOLDER[lang]))
    items = "".join(
        '<a href="%s" hreflang="%s" lang="%s"%s>%s</a>' % (
            (up + FOLDER[key] + here) or "./", key, key, ' aria-current="page"' if key == lang else "", name)
        for key, name in NAMES)
    box = '<div class="langs" role="group" aria-label="%s">%s</div>' % (SWITCH_LABEL[lang], items)
    page = SWITCH.sub(lambda m: box, page, count=1)
    if 'hreflang="zh-Hans" href=' not in page.split("</head>")[0]:
        page = HANT_LINK.sub(lambda m: m.group(0) + '\n<link rel="alternate" hreflang="zh-Hans" href="%s">'
                             % m.group(1).replace("/zh/", "/zh-hans/"), page, count=1)
    return page


def _address(value, base):
    if value.startswith(base + "/zh/"):
        return base + "/zh-hans/" + value[len(base) + 4:]
    return re.sub(r"^((?:\.\./)*)zh/", r"\1zh-hans/", value)


def _keep(text, wrap):
    """`text` converted, but what is marked: with `wrap` it is also said to be Traditional Chinese."""
    pieces = re.split("([^]*)", text)
    return "".join(
        ('<span lang="zh-Hant">%s</span>' % p[1:-1] if wrap else p[1:-1]) if p.startswith(KEEP) else zhhans.convert(strip(p))
        for p in pieces)


def _json_ld(body, base):
    def walk(value, key=""):
        if isinstance(value, dict):
            return {k: walk(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v, key) for v in value]
        if not isinstance(value, str):
            return value
        if key == "inLanguage":
            return "zh-Hans" if value == "zh-Hant" else value
        if key in LD_TEXT:
            return _keep(value, False)
        return _address(value, base)

    text = json.dumps(walk(json.loads(body)), ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _tag(token, name, base):
    attrs = dict(ATTR.findall(token))
    if "hreflang" in attrs:                        # the links between the languages are written by switch()
        return token
    text_content = name == "meta" and (attrs.get("name") or attrs.get("property")) in META

    def one(m):
        key, value = m.group(1), m.group(2)
        if key in TEXT_ATTRS or (key == "content" and text_content):
            value = _keep(value, False)
        elif key in ("href", "src") or (key == "content" and attrs.get("property") == "og:url"):
            value = _address(value, base)
        elif name == "html" and key == "lang":
            value = "zh-Hans"
        elif key == "content" and attrs.get("property") == "og:locale":
            value = "zh_CN"
        return '%s="%s"' % (key, value)

    return ATTR.sub(one, token)


def converted(text, name):
    """The part of a file of zh/ that the table is used on: without quoted sources, code and boards."""
    text = KEPT.sub("", text)
    if not name.endswith(".html"):
        return CODE_OR_ADDRESS.sub("", text)
    text = re.sub(r'<svg class="(?:%s)".*?</svg>' % "|".join(BOARDS), "", text, flags=re.S)
    text = re.sub(r'<(blockquote|span|a)\b[^>]*\slang="zh-Hant"[^>]*>.*?</\1>', "", text, flags=re.S)
    text = re.sub(r'<(code|pre|script|style)\b(?![^>]*\s(?:data-prose|type="application/ld))[^>]*>.*?</\1>', "", text, flags=re.S)
    return re.sub(r' (?:href|src)="[^"]*"', "", text)


def page(text, rel, base):
    """One HTML page of zh/ as its Simplified page."""
    out, run = [], []                              # run: the places in `out` of the texts of one sentence
    skip, depth, ld, kept_on_page, in_body = None, 0, False, False, False

    def flush():
        nonlocal kept_on_page
        parts = [out[i] for i in run]
        if any(KEEP in p for p in parts):
            kept_on_page = True
            for i in run:
                out[i] = _keep(out[i], True)
        elif parts:
            for i, part in zip(run, zhhans.convert_parts(parts)):
                out[i] = part
        del run[:]

    for n, token in enumerate(TOKEN.split(text)):
        if n % 2 == 0:
            if ld and token.strip():
                out.append(_json_ld(token, base))
                continue
            out.append(token)
            if token and not skip:
                if in_body:
                    run.append(len(out) - 1)
                else:
                    out[-1] = _keep(token, False)      # <title>: plain text, nothing can be wrapped in it
            continue
        found = TAG.match(token)
        if not found:
            out.append(token)
            continue
        closing, name = found.group(1), found.group(2).lower()
        if name not in INLINE:
            flush()
        if skip:
            out.append(token)
            if name == skip:
                depth += -1 if closing else (0 if token.endswith("/>") else 1)
                if depth == 0:
                    skip, ld = None, False
            continue
        attrs = dict(ATTR.findall(token))
        kept = attrs.get("lang") == "zh-Hant" and name != "html" and "hreflang" not in attrs
        prose = name in ("code", "pre") and re.search(r"\sdata-prose(?=[\s>])", token)    # words a person reads and copies
        board = name == "svg" and attrs.get("class") in BOARDS                 # the pieces and the river are not converted
        if not closing and name not in VOID and not token.endswith("/>") and (kept or board or name in ("code", "pre", "script", "style") and not prose):
            flush()
            out.append(_tag(token, name, base))
            skip, depth, ld = name, 1, attrs.get("type") == "application/ld+json"
            kept_on_page = kept_on_page or kept
            continue
        in_body = in_body or name == "body"
        out.append(token if closing else _tag(token, name, base))
    flush()
    result = strip("".join(out))
    result = switch(result, rel, "zh-Hans")
    note = '由繁体自动转换，<a href="%s">用词有误请回报</a>。' % REPORT
    if kept_on_page:
        note += "引述的原文保留繁体，一字不改。"
    if "record.txt" in result:
        note += "game.json、record.txt 是繁体原档。"
    return result.replace("</footer>", '<div class="wrap"><p class="hans-note">%s</p></div></footer>' % note, 1)


CODE_OR_ADDRESS = re.compile(r"(```.*?```|`[^`\n]*`|https?://[^\s<>()\"'，。、）]+)", re.S)


def plain(text, base):
    """A Markdown or llms file of zh/ as its Simplified file: code and addresses stay, and only this project's own links move
    (not one in a contributed line, which starts with "| ")."""
    lines = []
    for line in text.split("\n"):
        pieces = CODE_OR_ADDRESS.split(line)
        ours = not line.startswith("| ")
        lines.append("".join((_address(p, base) if ours else p) if i % 2 else _keep(p, False) for i, p in enumerate(pieces)))
    return "\n".join(lines).rstrip("\n") + "\n\n由繁体自动转换，用词有误请回报：%s\n" % REPORT
