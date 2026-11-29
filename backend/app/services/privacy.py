"""What project information may leave this computer for a live AI provider.

1. Dataset content is allow-listed. Only numeric columns that the researcher marked "share with live AI"
   are described, and an identifier-like column cannot be marked. (Bundled simulated samples are
   treated as marked.) Everything about other columns is rebuilt without them, not edited out of text.
2. Uploaded filenames and email addresses are removed from all outgoing text.
3. The caller must confirm the exact outgoing payload (see AIService.generate).

Identifier detection by name and value is a second safeguard, not the main one: it can miss identifiers,
and it can be wrong about a measurement. In local analysis it only changes what is ticked by default; the
user may include such a column. That choice never makes the column shareable.
Names or other personal details typed into project text cannot be detected reliably; the confirmation
preview is where a person has to catch them.
"""

import re
from types import SimpleNamespace

from . import analysis_reading

import pandas as pd

_IDENTIFIER_TOKENS = {
    "id", "ids", "uid", "uuid", "guid", "identifier", "ssn", "nhs", "email", "passport", "surname",
    "firstname", "lastname", "forename", "fullname", "username", "dob", "birthdate", "birthday",
    "postcode", "zipcode",
}
_SUFFIX = r"(?:_?(?:id|no|num|number|code|ref|name|key))"
# on their own these words name a person or a record
_IDENTIFIER_PHRASE = re.compile(
    rf"^(?:student|pupil|learner|patient|participant|candidate|employee|admission|enrol?ment|matric(?:ulation)?)s?"
    rf"{_SUFFIX}?$"
)
# these are also ordinary scientific words ("roll" angle, "registration" error), so they need an ID-like ending
_AMBIGUOUS_PHRASE = re.compile(rf"^(?:subject|person|member|child|user|roll|registration)s?{_SUFFIX}$")
# contact details, but not "mobile_phase", "address_bits" or "phone_battery"
_CONTACT_PHRASE = re.compile(
    r"^(?:(?:home|student|pupil|parent|guardian|contact|postal|street|work|emergency|e)_)?"
    r"(?:phone|mobile|telephone|address|mail)(?:_(?:number|no|num|address|line))*$"
)
_LENGTH_UNITS = {"mm", "cm", "m", "um", "nm"}  # "tube_id_mm" is an inner diameter
_LONG_ID_MINIMUM = 100_000
# a time or unit word marks a measurement, so the value rule (not the name rule) is skipped
_MEASURED_TOKENS = {
    "time", "timestamp", "elapsed", "date", "epoch", "unix", "ns", "us", "ms", "s", "sec", "secs", "seconds",
    "min", "mins", "minutes", "h", "hours", "days", "count", "counts", "cells", "reads", "mm", "cm", "m",
    "km", "um", "nm", "mg", "g", "kg", "ug", "ml", "l", "ul", "hz", "khz", "pa", "kpa", "lux", "ppm", "ppb",
    "bp", "mv", "v", "ma", "w", "j", "kj", "n", "mol", "ohm", "bytes",
}

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
UPLOAD_PLACEHOLDER = "[uploaded file]"
EMAIL_PLACEHOLDER = "[email removed]"


def _words(name: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)  # studentID -> student_ID
    return [w for w in re.split(r"[^a-z]+", spaced.lower()) if w]


def identifier_name(name: str) -> bool:
    words = _words(name)
    if not words:
        return False
    joined = "_".join(words)
    if any(p.match(joined) for p in (_IDENTIFIER_PHRASE, _AMBIGUOUS_PHRASE, _CONTACT_PHRASE)):
        return True
    for position, word in enumerate(words):
        diameter = word == "id" and position + 1 < len(words) and words[position + 1] in _LENGTH_UNITS
        if word in _IDENTIFIER_TOKENS and not diameter:
            return True
    return False


def identifier_values(series: pd.Series) -> bool:
    """Whole numbers of six or more digits, never repeating: how record numbers usually look."""
    values = series.dropna()
    if values.size < 3 or not pd.api.types.is_numeric_dtype(values):
        return False
    return bool(values.is_unique and (values % 1 == 0).all() and values.min() >= _LONG_ID_MINIMUM)


def is_identifier(name: str, series: pd.Series | None = None) -> bool:
    if identifier_name(name):
        return True
    if series is None or any(w in _MEASURED_TOKENS for w in _words(name)):
        return False
    return identifier_values(series)


def column_is_identifier(column: dict) -> bool:
    # datasets uploaded before this flag existed are judged by name until their sharing is saved
    return bool(column.get("identifier")) or identifier_name(column["name"])


def shareable_columns(dataset) -> list[str]:
    return [
        c["name"] for c in dataset.meta["columns"]
        if c["type"] == "numeric" and not column_is_identifier(c)
        and (dataset.is_sample or c.get("share_with_ai") is True)
    ]


def dataset_view(dataset, label: str = "uploaded dataset"):
    """A stand-in for a dataset that holds only what may be shared. It has no real filename."""
    allowed = set(shareable_columns(dataset))
    columns = [
        {"name": c["name"], "type": c["type"], "description": c.get("description", ""), "unit": c.get("unit", "")}
        for c in dataset.meta["columns"] if c["name"] in allowed
    ]
    return SimpleNamespace(
        filename=label, is_sample=dataset.is_sample,
        meta={"columns": columns, "row_count": dataset.meta["row_count"]},
    )


def analysis_view(analysis, *, small_sample: int, methods: dict):
    """Rebuilds an analysis from allow-listed columns only. Saved AI or offline text is never copied."""
    dataset = analysis.dataset
    view = dataset_view(dataset)
    allowed = {c["name"] for c in view.meta["columns"]}
    results = analysis.results
    statistics = {name: value for name, value in analysis.statistics.items() if name in allowed}

    trend = results.get("trend")
    if not (trend and trend.get("x") in allowed and trend.get("y") in allowed):
        trend = None
    models = results.get("models") if trend else None
    if models and not {models.get("x"), models.get("y")} <= allowed | {None}:
        models = None

    pairs = [
        p for p in (results.get("correlation") or {}).get("pairs", []) if p["a"] in allowed and p["b"] in allowed
    ]
    correlation = {"columns": [c for c in results["correlation"]["columns"] if c in allowed], "pairs": pairs} \
        if pairs else None
    outliers = {name: v for name, v in (results.get("outliers") or {}).items() if name in statistics}

    missing = {c["name"]: c["missing"] for c in dataset.meta["columns"] if c["name"] in statistics and c["missing"]}
    rows = results["row_count"]
    flags = [f for f in results.get("placeholder_flags", []) if f["column"] in allowed]
    issues = [analysis_reading.placeholder_message(f) for f in flags]
    issues += [f"'{name}' has {count} missing value(s) out of {rows} rows." for name, count in missing.items()]
    issues += [
        f"'{name}' has {v['total']} value(s) outside the IQR fences."
        for name, v in outliers.items() if v.get("total")
    ]
    if rows < small_sample:
        issues.append(f"Small dataset ({rows} rows): estimates are very sensitive to individual values.")
    issues += [
        f"'{name}' is constant." for name, s in statistics.items() if s["count"] > 1 and s["min"] == s["max"]
    ]

    return SimpleNamespace(
        dataset=view,
        statistics=statistics,
        results={
            "row_count": rows, "trend": trend, "models": models, "correlation": correlation,
            "outliers": outliers, "quality": {"missing_by_column": missing, "issues": issues},
            "methods": methods,
        } | ({"placeholder_flags": flags} if "placeholder_flags" in results else {}),
        interpretation=None,
    )


def _name_patterns(filenames) -> list[re.Pattern]:
    targets = set()
    for name in filenames:
        if not name:
            continue
        targets.add(name)
        stem = name.rsplit(".", 1)[0]
        # a plain word such as "cooling" is left alone, or ordinary text would be damaged
        if len(stem) >= 5 and re.search(r"[_\-\s0-9]", stem):
            targets.add(stem)
    return [re.compile(re.escape(t), re.IGNORECASE) for t in sorted(targets, key=len, reverse=True)]


def scrub_text(text: str, filenames=()) -> str:
    text = _EMAIL.sub(EMAIL_PLACEHOLDER, text)
    for pattern in _name_patterns(filenames):
        text = pattern.sub(UPLOAD_PLACEHOLDER, text)
    return text
