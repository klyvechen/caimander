"""Builds the static pages and sitemap.xml of the workflows (SPEC section 15.4). No trackers or third-party files.

The pages come from string.Template files (`${field}`). A text field is escaped here; a field whose name ends in `_html`
is a piece this module made from escaped parts. A template that uses a field this module does not give fails the build,
and the flow template must hold the three fixed fields, so a template cannot drop the reminder."""
import html
import json
import hashlib
import os
import re
import shutil
import string
from xml.sax.saxutils import escape as xml_escape

from .. import i18n
from ..files import read_regular
from . import schema

HERE = os.path.dirname(os.path.abspath(__file__))
BUILTIN = os.path.join(HERE, "templates")
MAX_TEMPLATE = 256 * 1024
PAGE_LANGS = (("en", "en", ""), ("zh", "zh-Hant", "zh/"))  # (key in a workflow file, html lang, folder prefix)
REPO = re.compile(r"[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}")
BASE = re.compile(r"https://[^\s\"'<>]{1,200}")
ALT_LABEL = {"en": "中文", "zh-Hant": "English"}  # each names the other language in that language
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
LABELS = ("roles", "handoff", "cards", "agents", "industry", "author", "updated", "contributors", "license")
FLOW_TEXT = {"lang", "id", "title", "summary", "agents", "industry", "industry_label", "updated", "author", "author_url",
             "canonical", "alt_url", "alt_lang", "alt_label", "discuss_url", "license", "license_url", "reminder",
             "discuss_text", "review_note", "license_footer", "root", "jsonld", "og_image"} | {"l_" + k for k in LABELS}
FLOW_HTML = {"heading_html", "roles_html", "steps_html", "cards_html", "contributors_html"}
FIELDS = {
    "flow": FLOW_TEXT | FLOW_HTML,
    "role": {"n", "name", "does"},
    "step": {"n", "text", "from", "to"},
    "card": {"n", "role", "title", "text"},
    "list": {"lang", "title", "summary", "canonical", "alt_url", "alt_lang", "alt_label", "license_footer", "root",
                  "items_html", "discuss_url", "discuss_text", "review_note", "license", "license_url", "jsonld", "og_image",
                  "likes", "days", "vote_url"},
    "item": {"id", "title", "title_html", "summary", "agents", "industry", "industry_label", "href", "updated", "author", "l_agents", "featured"},
}
REQUIRED = {"flow": ("reminder", "discuss_url", "license_footer")}


class BuildError(Exception):
    """args[0] is a ready message."""


def _text(lang, key, **values):
    return i18n.TEXT[lang]["hub.page." + key].format(**values)


def _esc(value):
    return html.escape(str(value), quote=True)


def _heading_html(title):
    # Keep short Chinese phrases together even without CSS auto-phrase support. One span around it all: some headings are flex
    # boxes, where each phrase would become a column of its own.
    return "<span>%s</span>" % re.sub(r"軟體開發小隊|開發|審查員|為什麼這樣寫|該放在|程式碼裡|還是分開放|試跑案例|兩個|隊形|做同一個|分租電費系統|象棋|理由|走法|對得上嗎|配對測試|第 [0-9]+(?:、[0-9]+)* 步|不合法答案|比較好|比較多",
                  r'<span class="phrase">\g<0></span>', _esc(title))


def _read_template(folder, key, name):
    """<folder>/<en|zh>/<name>.html first, then <folder>/<name>.html."""
    name += ".html"
    for path in (os.path.join(folder, key, name), os.path.join(folder, name)):
        try:
            return read_regular(path, MAX_TEMPLATE)
        except OSError:
            continue
    raise BuildError(i18n.t("hub.template_missing", name=name))


def load_templates(folder, key):
    """{name: Template} for one language; every file of FIELDS must be there, use only the fields given, and hold the
    required ones."""
    out = {}
    for name, allowed in FIELDS.items():
        raw = _read_template(folder, key, name)
        if len(raw) > MAX_TEMPLATE:
            raise BuildError(i18n.t("hub.template_missing", name=name + ".html"))
        template = string.Template(raw.decode("utf-8"))
        used = {m.group("named") or m.group("braced") for m in template.pattern.finditer(template.template)
                if m.group("named") or m.group("braced")}
        for field in sorted(used - allowed):
            raise BuildError(i18n.t("hub.template_field", name=name + ".html", field=field))
        for field in REQUIRED.get(name, ()):
            if field not in used:
                raise BuildError(i18n.t("hub.template_must", name=name + ".html", field=field))
        invalid = [m for m in template.pattern.finditer(template.template) if m.group("invalid") is not None]
        if invalid:
            raise BuildError(i18n.t("hub.template_field", name=name + ".html", field="$"))
        out[name] = template
    return out


def _fill(template, values):
    return template.substitute({k: (v if k.endswith("_html") or k == "jsonld" else _esc(v))
                                for k, v in values.items()})


def _json(data):
    """JSON for a <script type="application/ld+json">: a < > or & in a text can not close the script or start a tag."""
    text = json.dumps(data, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _pick(value, key):
    return value[key]


def flow_page(data, key, lang, templates, repo, base):
    prefix = dict((k, p) for k, _, p in PAGE_LANGS)[key]
    other = [(k, lg, p) for k, lg, p in PAGE_LANGS if k != key][0]
    wid = data["id"]
    roles = "".join(_fill(templates["role"], {"n": i + 1, "name": r["name"], "does": r["does"][key]})
                    for i, r in enumerate(data["roles"]))
    steps = "".join(_fill(templates["step"], {"n": i + 1, "text": s["text"][key], "from": s["from"], "to": s["to"]})
                    for i, s in enumerate(data["handoff"]))
    cards = "".join(_fill(templates["card"], {"n": i + 1, "role": c["role"], "title": c["title"][key],
                                                    "text": c["text"][key]}) for i, c in enumerate(data["cards"]))
    people = ", ".join('<a href="https://github.com/%s">%s</a>' % (_esc(p), _esc(p)) for p in data.get("contributors", []))
    values = {
        "heading_html": _heading_html(data["title"][key]),
        "lang": lang, "id": wid, "title": data["title"][key], "summary": data["summary"][key], "agents": data["agents"],
        "industry": data["industry"], "industry_label": i18n.TEXT[lang]["hub.industry." + data["industry"]],
        "updated": data["updated"], "author": data["author"], "author_url": "https://github.com/" + data["author"],
        "canonical": "%s/%sworkflows/%s/" % (base, prefix, wid), "alt_url": "%s/%sworkflows/%s/" % (base, other[2], wid),
        "alt_lang": other[1], "alt_label": ALT_LABEL[lang],
        "discuss_url": "https://github.com/%s/discussions?discussions_q=%s" % (repo, wid),
        "license": schema.LICENSE, "license_url": LICENSE_URL,
        "reminder": _text(lang, "reminder"), "discuss_text": _text(lang, "discuss"),
        "review_note": _text(lang, "review_note"), "license_footer": _text(lang, "license_footer", author=data["author"]),
        "root": "../" * (3 if prefix else 2),
        "og_image": base + "/assets/og.png", "roles_html": roles, "steps_html": steps, "cards_html": cards, "contributors_html": people,
    }
    values.update({"l_" + k: _text(lang, "l_" + k) for k in LABELS})
    values["jsonld"] = _json({
        "@context": "https://schema.org", "@type": "HowTo", "name": data["title"][key],
        "description": _text("en", "data_note") + " " + _text("zh-Hant", "data_note") + " " + data["summary"][key], "inLanguage": lang, "url": values["canonical"],
        "step": [{"@type": "HowToStep", "position": i + 1, "name": "%s -> %s" % (st["from"], st["to"])}
                 for i, st in enumerate(data["handoff"])]})  # the text of a step is the contributor's: not here
    return _fill(templates["flow"], values)


def list_page(workflows, key, lang, templates, repo, base):
    prefix = dict((k, p) for k, _, p in PAGE_LANGS)[key]
    other = [(k, lg, p) for k, lg, p in PAGE_LANGS if k != key][0]
    items = "".join(_fill(templates["item"], {
        "id": w["id"], "title": w["title"][key], "title_html": _heading_html(w["title"][key]), "summary": w["summary"][key], "agents": w["agents"],
        "industry": w["industry"], "industry_label": i18n.TEXT[lang]["hub.industry." + w["industry"]],
        "href": w["id"] + "/", "updated": w["updated"], "author": w["author"], "l_agents": _text(lang, "l_agents"),
        "featured": _text(lang, "featured") if w["id"] in schema.FEATURED else "",
    }) for w in workflows)
    return _fill(templates["list"], {
        "lang": lang, "title": _text(lang, "list_title"), "summary": _text(lang, "list_summary"),
        "canonical": "%s/%sworkflows/" % (base, prefix), "alt_url": "%s/%sworkflows/" % (base, other[2]),
        "alt_lang": other[1], "alt_label": ALT_LABEL[lang], "license_footer": _text(lang, "license_list"),
        "root": "../" * (2 if prefix else 1), "items_html": items, "og_image": base + "/assets/og.png",
        "jsonld": _json({"@context": "https://schema.org", "@type": "ItemList", "inLanguage": lang,
                         "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": w["title"][key],
                                              "url": "%s/%sworkflows/%s/" % (base, prefix, w["id"])}
                                             for i, w in enumerate(workflows)]}),
        "discuss_url": "https://github.com/%s/discussions" % repo, "discuss_text": _text(lang, "discuss"),
        "review_note": _text(lang, "review_note"), "license": schema.LICENSE, "license_url": LICENSE_URL,
        "likes": schema.VOTE_LIKES, "days": schema.VOTE_DAYS,
        "vote_url": "https://github.com/%s/pulls?q=is%%3Apr+is%%3Aopen+label%%3A%s+sort%%3Areactions-%%2B1-desc" % (repo, schema.SUBMISSION_LABEL),
    })


def _simplified(out, base, untranslated):
    """out/zh-hans from every page and text file of out/zh (also the ones written by hand), then the marks leave out/zh."""
    from . import hans
    from .. import zhhans
    source = os.path.join(out, "zh")
    for root, dirs, files in os.walk(source):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in sorted(files):
            path = os.path.join(root, name)
            if not name.endswith((".html", ".md", ".txt")) or os.path.islink(path):
                continue
            rel = os.path.relpath(path, source).replace(os.sep, "/")
            with open(path, encoding="utf-8") as f:
                text = f.read()
            made = hans.page(text, rel, base) if name.endswith(".html") else hans.plain(text, base)
            if untranslated is not None:
                untranslated.update(zhhans.unknown(hans.converted(text, name)))
            if hans.KEEP in text:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(hans.strip(text))
            target = os.path.join(out, "zh-hans", *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(made)


def sitemap(out, base, dated, skip=()):
    """sitemap.xml over every .html under out except the templates and 404.html, with the other language where it exists."""
    rels = []
    for root, dirs, files in os.walk(out):
        dirs[:] = [d for d in dirs if d != "templates" and not os.path.islink(os.path.join(root, d))]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), out).replace(os.sep, "/")
            if name.endswith(".html") and rel != "404.html" and rel not in skip and not os.path.islink(os.path.join(root, name)):
                rels.append(rel)
    rels = sorted(rels)
    have = set(rels)

    def url(rel):
        rel = re.sub(r"(^|/)index\.html$", r"\1", rel)
        return base + "/" + rel

    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for rel in rels:
        folder = next((f for f in ("zh-hans/", "zh/") if rel.startswith(f)), "")
        same = rel[len(folder):]
        twins = [(lang, f + same) for lang, f in (("en", ""), ("zh-Hant", "zh/"), ("zh-Hans", "zh-hans/")) if f + same in have]
        lines.append("<url><loc>%s</loc>" % xml_escape(url(rel)))
        dates = [dated[r] for r in (rel, "zh/" + same) if r in dated]
        if dates:
            lines.append("<lastmod>%s</lastmod>" % dates[0])
        if len(twins) > 1:
            for hreflang, target in twins + [("x-default", twins[0][1])]:
                lines.append('<xhtml:link rel="alternate" hreflang="%s" href="%s"/>' % (hreflang, xml_escape(url(target))))
        lines.append("</url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def _follow_base(source, path, base):
    """site/templates/404.html to <out>/404.html. The page cannot use relative links (it is served from any depth): its address and
    its root-relative paths are written for caimander.com, so they are made again for this base. No such template: no 404 page."""
    try:
        with open(source, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return
    root = re.sub(r"^https://[^/]+", "", base)
    text = text.replace("https://caimander.com", base)
    text = re.sub(r'(href|src)="/(?!/)', lambda m: '%s="%s/' % (m.group(1), root), text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


ASSET = re.compile(r'((?:href|src)="(?:[^":?#]*/)?assets/([\w.-]+\.(?:css|js)))(?:\?v=[0-9a-f]*)?"')


def _stamp(out):
    """Every page's links to the stylesheet and scripts carry a hash of the file, so a cache in front of the site cannot pair a new
    page with an old file. The files keep their names. This rewrites the hand-written pages under out too."""
    hashes = {}

    def stamped(m):
        name = m.group(2)
        if name not in hashes:
            try:
                with open(os.path.join(out, "assets", name), "rb") as f:
                    hashes[name] = hashlib.sha256(f.read()).hexdigest()[:10]
            except OSError:
                hashes[name] = None
        return m.group(0) if hashes[name] is None else '%s?v=%s"' % (m.group(1), hashes[name])

    for root, dirs, files in os.walk(out):
        dirs[:] = [d for d in dirs if d != "templates" and not os.path.islink(os.path.join(root, d))]
        for name in files:
            path = os.path.join(root, name)
            if not name.endswith(".html") or os.path.islink(path):
                continue
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
            new = ASSET.sub(stamped, text)
            if new != text:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(new)


def build(workflows, out, templates_dir, repo, base, article_list=(), faq=None, untranslated=None):
    """Writes the pages of the (already checked) workflows under out; returns the number of pages.

    out/workflows, out/articles, their zh/ twins and all of out/zh-hans are made again every time and are for these pages only.
    The characters the Simplified table does not know are added to `untranslated`."""
    if not REPO.fullmatch(repo):
        raise BuildError(i18n.t("hub.bad_repo"))
    if not BASE.fullmatch(base):
        raise BuildError(i18n.t("hub.bad_base_url"))
    base = base.rstrip("/")
    pages, dated = {}, {}
    ordered = sorted(workflows, key=lambda w: w["id"])
    for key, lang, prefix in PAGE_LANGS:
        templates = load_templates(templates_dir, key)
        pages[prefix + "workflows/index.html"] = list_page(ordered, key, lang, templates, repo, base)
        for w in ordered:
            rel = "%sworkflows/%s/index.html" % (prefix, w["id"])
            pages[rel] = flow_page(w, key, lang, templates, repo, base)
            dated[rel] = w["updated"]
    from . import articles  # here: articles imports names from this module
    more, more_dated, skip = articles.pages(sorted(article_list, key=lambda a: a["id"]), templates_dir, repo, base)
    pages.update(more)
    dated.update(more_dated)
    from . import aiseo, hans
    pages = aiseo.decorate(pages, base)
    pages.update(aiseo.files(ordered, sorted(article_list, key=lambda a: a["id"]), base, faq))
    for a in article_list:                              # the files a game article offers for download, written beside its page
        pages.update({"articles/%s/%s" % (a["id"], name): text for name, text in a.get("files", {}).items()})
    for rel, text in pages.items():                     # the three-way switch; the marks of quoted source texts stay for zh-hans
        if rel.endswith(".html"):
            zh = rel.startswith("zh/")
            pages[rel] = hans.switch(text, rel[3:] if zh else rel, "zh-Hant" if zh else "en")
    for target in [os.path.join(out, "zh-hans")] + [os.path.join(out, p + part) for p in ("", "zh/") for part in ("workflows", "articles")]:
        if os.path.islink(target):
            raise BuildError(i18n.t("hub.stray"))
        if os.path.isdir(target):
            shutil.rmtree(target)
    try:
        for rel, text in pages.items():
            path = os.path.join(out, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(hans.strip(text) if not rel.startswith("zh/") else text)
        _simplified(out, base, untranslated)
        _follow_base(os.path.join(templates_dir, "404.html"), os.path.join(out, "404.html"), base)
        _stamp(out)
        with open(os.path.join(out, "sitemap.xml"), "w", encoding="utf-8") as f:
            f.write(sitemap(out, base, dated, skip))
    except (OSError, UnicodeError):  # a fixed message: the error text could carry a path or a piece of a workflow
        raise BuildError(i18n.t("hub.write_failed"))
    return sum(1 for rel in pages if rel.endswith(".html"))
