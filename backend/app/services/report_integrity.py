"""Keeps typed and stored text from looking like LabMate's own headings or like an approval.

Two layers, of very different strength:

1. Structure (does not depend on wording): section headings come from the server; every heading, underline
   heading or HTML tag in text that is not LabMate's own is escaped; typed text is quoted under a label.
2. Wording (`imitates_approval`): refuses report titles that read like an approval or official review.
   It is a word list. It can be evaded by rephrasing, other languages or look-alike letters.
"""

import re
import unicodedata

_HEADING = re.compile(r"^((?:[ \t]|>|[-*+][ \t]|\d+[.)][ \t])*)(#{1,6})(?=[ \t]|$)")
_UNDERLINE = re.compile(r"^((?:[ \t]|>)*)(=+|-+)[ \t]*$")
_HTML = re.compile(r"<(?=[A-Za-z/!?])")
# an unclosed code fence would turn every later heading of an export into code
_FENCE = re.compile(r"^((?:[ \t]|>|[-*+][ \t]|\d+[.)][ \t])*)(`{3,}|~{3,})")


def one_line(value) -> str:
    """Text as a single line, whatever kind of line break it holds."""
    return " ".join(str(value).split())


def no_html(text: str) -> str:
    return _HTML.sub("&lt;", text)


def escape_markup(text: str, allowed: tuple[str, ...] = ()) -> str:
    """No line of `text` can be read as a heading, a code fence or HTML, except the exact lines in `allowed`.
    A second application changes nothing but trailing line breaks."""
    out: list[str] = []
    for line in str(text).splitlines():  # splits on every kind of line break
        line = _FENCE.sub(lambda m: f"{m[1]}\\{m[2]}", no_html(line))
        if line not in allowed:
            line = _HEADING.sub(lambda m: f"{m[1]}\\{m[2]}", line)
            underline = _UNDERLINE.match(line)
            if underline and out and out[-1].strip(" >\t"):
                line = f"{underline[1]}\\{line[len(underline[1]):]}"
        out.append(line)
    return "\n".join(out)


def quoted(text: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.split("\n")]


_APPROVAL = [re.compile(pattern) for pattern in (
    r"safety information \(added by",
    r"\b(?:approv\w*|certif\w*|authori[sz]\w*|endors\w*|signed[ -]?off|sign[ -]off|cleared by|vetted)\b",
    r"\b(?:safety|risk|adults?|teachers?|supervisors?|labmate|official(?:ly)?|ethics)\b.{0,40}?\b(?:checked|"
    r"checks? (?:passed|complete\w*|done)|review(?:ed)?\W{0,3}(?:complete\w*|passed|done)|assessment\W{0,3}"
    r"(?:complete\w*|passed|done)|passed|complete[d]?|confirmed|verified|reviewed)\b",
    r"\b(?:verified|checked|reviewed|confirmed)\b.{0,40}?\b(?:safe|safety|adults?|teachers?|supervisors?|labmate)\b",
    r"\bsafe to (?:carry|do|perform|run|repeat|proceed|use|try|conduct)\b",
)]


def imitates_approval(text: str) -> bool:
    plain = unicodedata.normalize("NFKC", str(text))
    plain = "".join(c for c in plain if unicodedata.category(c) != "Cf")  # zero-width and similar characters
    plain = " ".join(plain.lower().split())
    return any(pattern.search(plain) for pattern in _APPROVAL)
