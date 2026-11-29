"""Verdict policy: LabMate gives no hypothesis verdict. A live result may describe a trend, nothing more.

Why no dataset qualifies:
- One series of measurements (a single run) never qualifies, however clean it looks.
- A replicated experiment could qualify only if a validated statistical method handled its structure and
  the dependence between its readings. LabMate has no such method.
- A run column, a file layout or a user's confirmation cannot show that observations are independent.

An earlier version of this module allowed verdicts from a straight-line screening rule. With no real
trend, that rule still gave verdicts for up to a fifth of strongly correlated datasets, so it was removed.
Adding a verdict again needs a method chosen and validated with a statistician or scientist, not a
change to this file alone.
"""

import logging
import re

from ..log_safety import describe_exception
from . import analysis_reading, safety
from .ai_providers import safe_model_name
from .ai_service import LOCKED_NOTICE
from .units import format_number

log = logging.getLogger("labmate.verdict")

POLICY_VERSION = 2

POLICY = (
    "LabMate gives no verdict at present. A single series of measurements never qualifies, and for replicated "
    "experiments it has no validated statistical method that accounts for their structure and the dependence between "
    "readings. A column, a file layout or a confirmation cannot show that observations are independent."
)
LIMITS = (
    "Your recorded expectation is kept so that you can state it before looking at results. LabMate does not judge "
    "your data against it."
)
LATE = "The expectation was recorded after results for this dataset had been calculated."
NOT_SCREENED = "LabMate gives no verdict. This live answer was saved under earlier rules; run it again."


def describe_trend(trend: dict | None) -> str | None:
    """What may be said about the fitted line through these rows. It never refers to an expectation."""
    if not trend or not trend.get("available"):
        return None
    said = (trend.get("reading") or {}).get("statement") or analysis_reading.UNREAD
    r_squared = trend.get("r_squared")
    fit = "R² is not defined" if r_squared is None else f"R² {format_number(r_squared, 3)}"
    return (
        f"Descriptive only, not a verdict: {said} (Across these {trend['n']} rows the calculated slope is "
        f"{format_number(trend['slope'], 4)}; {fit}.) It is not evidence for or against a hypothesis."
    )


def screen(expectation: dict | None, hypothesis: str, trend: dict | None) -> dict:
    """The only possible result is "inconclusive". Cautions add context; none of them could change it."""
    cautions = []
    if not hypothesis.strip():
        cautions.append("No hypothesis is recorded for this project.")
    if not expectation:
        cautions.append("No expected direction is recorded for this dataset.")
    if trend and trend.get("available"):
        cautions += list(trend.get("notes", []))[:3]
    late = [LATE] if expectation and expectation.get("recorded_after_results") else []
    return {
        "version": POLICY_VERSION,
        "result": "inconclusive",
        "expectation": expectation,
        "reasons": [POLICY],
        "cautions": cautions,
        "description": describe_trend(trend),
        "note": " ".join([*late, LIMITS]),
    }


def apply(content: dict, screening: dict | None) -> str | None:
    """Replaces a live model's assessment. Returns a warning if the model had offered a verdict."""
    stated = content["hypothesis_assessment"]["verdict"]
    reasoning = f"No verdict. {POLICY}" if screening else NOT_SCREENED
    content["hypothesis_assessment"] = {"verdict": "inconclusive", "reasoning": reasoning}
    # the direction the model chose is not repeated: that would pass its verdict on
    return None if stated == "inconclusive" else "The model offered a verdict. It was removed."


# the only saved notices and warnings that are served again: fixed sentences written by LabMate, matched exactly
_KEPT_NOTICES = (
    LOCKED_NOTICE,
    "Live AI is not configured. Offline fallback: this is rule-based output. It was NOT written by a language model.",
)
_KEPT_WARNINGS = re.compile(
    r"The model offered a verdict\. It was removed\.|\d{1,4} statement\(s\) were withheld because AI text may not "
    r"declare a hypothesis supported or contradicted, or a cause established\. This wording filter can miss "
    r"rephrasings\."
)
_TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)?")


# a saved model name is shown inside LabMate's own label, so one that reads like a claim is dropped
_CLAIM_IN_NAME = re.compile(
    r"approv|verif|certif|safe|support|contradict|confirm|prove|review|endors|teacher|adult|labmate|official|hypothes",
    re.IGNORECASE,
)


def _shown_model(value) -> str | None:
    name = safe_model_name(value)
    return None if name is None or _CLAIM_IN_NAME.search(name) else name


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _withheld_content() -> dict:
    text = safety.SAVED_AI_WITHHELD
    return {
        "summary": text, "observations": [], "possible_interpretation": text, "variable_relationships": [],
        "hypothesis_assessment": {}, "alternative_explanations": [], "potential_experimental_errors": [],
        "limitations": [], "follow_up_experiments": [], "uncertainty": text, "model_and_residual_notes": [],
    }


def presented(saved, rebuild=None, rescreen=None) -> dict | None:
    """The only form in which a saved interpretation may be shown, exported or quoted.

    NO SAVED TEXT IS EVER SERVED, whatever source, provider or model the record names:
    - a record marked as offline is rebuilt by `rebuild()` from the stored calculations;
    - anything else, and any record that cannot be rebuilt, is withheld.
    Every verdict is "inconclusive". The result is built field by field, so nothing else in the record comes
    through. The stored record is not changed.
    """
    if saved is None or saved == {}:
        return None
    record = _dict(saved)
    stored = _dict(record.get("provenance"))
    source = stored.get("source")
    content = None
    if source == "local_fallback" and rebuild:
        try:
            content = rebuild()
        except Exception as exc:  # old or damaged calculations: withhold rather than fall back to saved text
            log.warning("A saved offline interpretation could not be rebuilt: %s", describe_exception(exc))
    rebuilt = content is not None
    screening = _dict(record.get("screening"))
    current = screening.get("version") == POLICY_VERSION
    if rebuilt:
        reasoning = content["hypothesis_assessment"]["reasoning"]
    else:
        content = _withheld_content()
        reasoning = f"No verdict. {POLICY}" if current or source != "live_llm" else NOT_SCREENED
    content = content | {
        "hypothesis_assessment": {"verdict": "inconclusive", "reasoning": reasoning},
        "follow_up_experiments": list(safety.NEXT_STEPS),
    }
    warnings = stored.get("warnings") if isinstance(stored.get("warnings"), list) else []
    generated = stored.get("generated_at")
    notice = stored.get("notice") if stored.get("notice") in _KEPT_NOTICES else safety.REBUILT_NOTICE
    live = source == "live_llm"
    provenance = {
        "source": "local_fallback" if rebuilt else "live_llm" if live else "unknown",
        "provider": None,
        "model": _shown_model(stored.get("model")) if live else None,
        "requested_model": _shown_model(stored.get("requested_model")) if live else None,
        "fallback_used": live and stored.get("fallback_used") is True,
        "notice": notice if rebuilt else safety.SAVED_AI_WITHHELD,
        "failure": None,
        "warnings": [w for w in warnings if isinstance(w, str) and _KEPT_WARNINGS.fullmatch(w)],
        "generated_at": generated if isinstance(generated, str) and _TIMESTAMP.fullmatch(generated) else "",
        "withheld": not rebuilt,
    }
    shown = {"content": content, "provenance": provenance}
    if live and current and rescreen:  # worked out again from the stored calculations, never copied
        try:
            fresh = rescreen()
        except Exception as exc:
            log.warning("A saved screening could not be worked out again: %s", describe_exception(exc))
        else:
            if screening.get("expectation") is None:
                fresh["expectation"] = None
            if screening.get("description") is None:
                fresh["description"] = None
            shown["screening"] = fresh
    return shown
