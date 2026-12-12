"""Hide token-like strings before anything is shown (SPEC section 6)."""
import re

from .i18n import t
_KNOWN = re.compile(
    r"-{5}BEGIN.*|(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{8,}"
    r"|github_pat_[A-Za-z0-9_]{8,}|xox[abprs]-[A-Za-z0-9-]{8,}|AKIA[0-9A-Z]{16}"
    r"|eyJ[A-Za-z0-9_.-]{16,})|(?<=Bearer )\S+|(?<=://)[^/\s]+:[^/\s]+(?=@)", re.S)
_LONG = re.compile(r"[A-Za-z0-9+_=-]{32,}")


def _secret(match):
    s = match.group()
    mixed = all(re.search(p, s) for p in ("[a-z]", "[A-Z]", "[0-9]"))
    return t("masked") if mixed or re.fullmatch(r"[0-9a-fA-F]+", s) else s


def mask(text):
    hidden = t("masked")
    return _LONG.sub(_secret, _KNOWN.sub(lambda match: hidden, text))
