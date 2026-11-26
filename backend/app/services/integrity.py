"""Heuristic scientific-integrity screening of live AI text.

These checks add visible warnings. They are pattern matches, not proof that text is correct:
they can miss problems and can raise false alarms.
"""

import re

# Negation only counts inside the same clause as the flagged phrase.
_CLAUSE_BREAK = re.compile(r"[,;:]|\b(?:and|but|so|yet|which|however|although)\b", re.IGNORECASE)
_FALSE_NEGATIONS = re.compile(
    r"\b(?:no doubt|no question|without (?:a )?doubt|not only|not surprising(?:ly)?|cannot be denied)\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(not|no|cannot|can't|doesn't|does not|do not|don't|never|without|neither|nor|isn't|insufficient to)\b",
    re.IGNORECASE,
)
_HEDGE = re.compile(r"\b(may|might|could|possibl[ey]|perhaps|potential(?:ly)?|whether|if)\b", re.IGNORECASE)

# (pattern, warning, hedged wording is acceptable, report sections that are exempt)
_PHRASE_CHECKS = [
    (
        r"\b(?:proves?|proved|proven|proof|definitively|conclusively|confirm(?:s|ed|ing)? (?:that|the|this|your|our))\b",
        "Uses certainty language. Experimental data can be consistent with a hypothesis but does not prove it.",
        False,
        {"follow_up_experiments"},
    ),
    (
        r"\b(?:significant(?:ly)?(?! (?:figures?|digits?))|statistical significance|p[- ]?values?|p\s*[<>=]\s*0?\.\d+)\b",
        "Mentions significance or p-values, but LabMate computed no significance tests.",
        False,
        {"follow_up_experiments"},
    ),
    (
        r"\b(?:(?:best|superior|correct|true|right|proper) (?:[a-z-]+ )?(?:model|fit)"
        r"|(?:model|fit) is (?:the )?(?:best|superior|correct|true))\b",
        "Calls a model best or correct. Fit diagnostics only compare the candidates tried on these rows.",
        False,
        {"follow_up_experiments"},
    ),
    (
        r"\bR(?:\^?2|²|[- ]squared)(?![\w-]).{0,80}?\b(?:valid(?:ity|ates?|ated)?|reliable|accurate experiment|sound)\b",
        "Treats a high R² as evidence of validity. R² describes how closely a model follows these rows, not whether "
        "the experiment or the model is valid.",
        False,
        {"follow_up_experiments"},
    ),
    (
        r"\b(?:causes|caused|causal(?:ly)?|leads? to|led to|results? in|because of|drives)\b",
        "Uses causal wording. Correlation or trend alone does not establish causation.",
        True,
        {"follow_up_experiments", "safety_considerations", "potential_error_sources", "methodology"},
    ),
]

_AUTHOR = r"[A-Z][A-Za-z'-]+(?: (?:and|&) [A-Z][A-Za-z'-]+)?"
_CITATION = re.compile(
    r"https?://|\bdoi\b|\bet al\.|\[\d{1,3}\]"
    rf"|\({_AUTHOR},? (?:19|20)\d{{2}}\)"  # (Smith, 2020)
    rf"|\b{_AUTHOR} \((?:19|20)\d{{2}}\)"  # Smith (2020)
    rf"|\b[Aa]ccording to {_AUTHOR},? (?:19|20)\d{{2}}"
)

# Matches numbers with a unit attached ("95.5C", "950s") and scientific notation, but not digits that
# are part of a name ("R2", "x0", "H2O") or ordinals ("10th").
_NUMBER = re.compile(r"(?<![A-Za-z_\d.])-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?!\.?\d)(?!(?:st|nd|rd|th)\b)")
# Conventions the app itself uses, which are not claims about the data.
_CONVENTIONS = re.compile(r"95\s?%(?=\s*(?:CI\b|confidence))|1\.5\s?(?:[×x*]\s?)?IQR", re.IGNORECASE)
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_PERCENT = re.compile(r"\s?(?:%|percent\b)", re.IGNORECASE)
# "1.075 × 10^-3", "1.075x10^{-3}" and "1.075×10⁻³" are rewritten as 1.075e-3
_TIMES_TEN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:×|x|\*|·)\s*10(?:\s*\^\s*\{?\s*([+\-−]?\d+)\s*\}?|\s*([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))"
)
_PLAIN_EXPONENT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻−", "0123456789+--")


def _normalize_numbers(text: str) -> str:
    text = _THOUSANDS.sub("", text)
    return _TIMES_TEN.sub(lambda m: f"{m[1]}e{(m[2] or m[3]).translate(_PLAIN_EXPONENT)}", text)


def _r_squared_values(value) -> list[float]:
    """R² is the only calculated fraction that may legitimately be quoted as a percentage."""
    found: list[float] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "r_squared" and isinstance(item, (int, float)):
                found.append(float(item))
            else:
                found.extend(_r_squared_values(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_r_squared_values(item))
    return found


def _unmatched_numbers(sentence: str, known: list[float], percentages: list[float]) -> set[str]:
    text = _normalize_numbers(_CONVENTIONS.sub(" ", _CITATION.sub(" ", sentence)))
    unmatched = set()
    for match in _NUMBER.finditer(text):
        token = match.group()
        if not _worth_checking(token) or _grounded(token, known):
            continue
        if _PERCENT.match(text, match.end()) and _grounded(token, percentages):
            continue
        unmatched.add(token)
    return unmatched
# Proposals about future work may legitimately contain new numbers.
_UNGROUNDED_SECTIONS = {"follow_up_experiments"}


def iter_strings(value, skip: frozenset[str] | set[str] = frozenset()):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in skip:
                yield from iter_strings(item, skip)
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item, skip)


def _sentences(value, skip=frozenset()) -> list[str]:
    return [s for text in iter_strings(value, skip) for s in re.split(r"(?<=[.!?])\s+|\n", text) if s]


def collect_numbers(value) -> list[float]:
    numbers: list[float] = []
    if isinstance(value, bool):
        return numbers
    if isinstance(value, (int, float)):
        numbers.append(float(value))
    elif isinstance(value, str):
        numbers.extend(float(m) for m in _NUMBER.findall(_THOUSANDS.sub("", value)))
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "methods":  # thresholds in method descriptions must not "ground" an invented value
                continue
            numbers.extend(collect_numbers(key))
            numbers.extend(collect_numbers(item))
    elif isinstance(value, list):
        for item in value:
            numbers.extend(collect_numbers(item))
    return numbers


def _worth_checking(token: str) -> bool:
    # single-digit integers ("two of 3 trials", list numbering) are too noisy to check
    return any(mark in token for mark in ".eE") or abs(int(token)) >= 10


def _grounded(token: str, known: list[float]) -> bool:
    """True if some supplied value rounds to the quoted one, at the precision it was quoted."""
    mantissa, _, exponent = token.lower().partition("e")
    places = len(mantissa.split(".")[1]) if "." in mantissa else 0
    value = abs(float(token))
    if exponent:
        tolerance = 0.5 * 10.0 ** (int(exponent) - places) + 1e-12 * value
    else:
        tolerance = 0.5 * 10**-places + 1e-9
    return any(abs(abs(k) - value) <= tolerance for k in known)


def _is_excused(sentence: str, start: int, hedges_allowed: bool) -> bool:
    clause = _CLAUSE_BREAK.split(sentence[:start])[-1]
    clause = _FALSE_NEGATIONS.sub(" ", clause)
    return bool(_NEGATION.search(clause) or (hedges_allowed and _HEDGE.search(clause)))


def screen(content: dict, context: dict | None = None) -> list[str]:
    warnings: list[str] = []

    for pattern, message, hedges_allowed, exempt in _PHRASE_CHECKS:
        flagged = next(
            (
                sentence
                for sentence in _sentences(content, exempt)
                for match in re.finditer(pattern, sentence, re.IGNORECASE)
                # a negation inside the match counts too: "R² does not show it is valid"
                if not _is_excused(sentence, match.start(), hedges_allowed) and not _NEGATION.search(match.group())
            ),
            None,
        )
        if flagged:
            warnings.append(f"{message} Check: “{flagged[:180]}”")

    if any(_CITATION.search(s) for s in _sentences(content)):
        warnings.append(
            "Contains what looks like a citation or link. LabMate has no literature access, so treat any "
            "reference as unverified and check that it exists."
        )

    if context is not None:
        known = collect_numbers(context)
        percentages = [100 * value for value in _r_squared_values(context)]
        unknown = sorted(
            set().union(
                *(_unmatched_numbers(s, known, percentages) for s in _sentences(content, _UNGROUNDED_SECTIONS))
            )
        )
        if unknown:
            warnings.append(
                "These numbers do not match any calculated value or project input, so verify them: "
                + ", ".join(unknown[:8])
            )
    return warnings
