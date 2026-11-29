"""Units, axis titles, number formatting and displayed equations: one definition for the whole app.

A unit guessed from a column name is only a hint. It is offered when the name ends in exactly one
unambiguous unit; compound names such as speed_m_s get none, because a wrong unit is worse than no unit.
"""

import math
import re
from collections.abc import Callable

import numpy as np

_UNIT_SUFFIXES = {
    "seconds": "s", "second": "s", "sec": "s", "s": "s", "ms": "ms", "minutes": "min", "min": "min",
    "hours": "h", "h": "h", "days": "d", "celsius": "°C", "kelvin": "K", "fahrenheit": "°F",
    "m": "m", "cm": "cm", "mm": "mm", "km": "km", "kg": "kg", "g": "g", "grams": "g", "mg": "mg", "ml": "mL",
    "pa": "Pa", "kpa": "kPa", "volts": "V", "ph": "pH",
}
# anything that can be part of a unit: two of these in a name suggest a compound unit
_UNIT_WORDS = set(_UNIT_SUFFIXES) | {
    "per", "j", "kj", "n", "a", "w", "k", "c", "v", "mol", "l", "ul", "ug", "hz", "khz", "um", "nm", "deg",
    "rad", "rpm", "ppm", "d",
}
# "min" may mean minimum and "m" may mean minutes, so each needs a word that settles it
_TIME_CONTEXT = {"time", "elapsed", "duration", "t", "period", "interval"}
_LENGTH_CONTEXT = {
    "length", "distance", "height", "width", "depth", "displacement", "position", "radius", "diameter",
    "altitude", "extension", "thickness",
}

FROM_NAME = "inferred from column name"
FROM_DATA_TAB = "set on the Data tab"
FROM_USER = "entered by user"
UNKNOWN = "no unit known; column name shown"


def _parts(column: str) -> list[str]:
    return [p for p in re.split(r"[_\s\-()\[\]]+", column) if p]


def infer_unit(column: str) -> str | None:
    """Reads a unit from a name suffix such as time_seconds, only when there is no real doubt."""
    parts = [p.lower() for p in _parts(column)]
    if len(parts) < 2:
        return None
    name, last = parts[:-1], parts[-1]
    if "per" in parts or any(p in _UNIT_WORDS for p in name[1:]):
        return None
    if len(parts) == 2 and name[0] in _UNIT_WORDS - {"t"}:  # "m_s" may well mean metres per second
        return None
    if last == "min" and not _TIME_CONTEXT & set(name):
        return None
    if last == "m" and not _LENGTH_CONTEXT & set(name):
        return None
    return _UNIT_SUFFIXES.get(last)


def resolve_unit(column: str, override: str | None = None, column_unit: str | None = None) -> dict:
    """Precedence: the setting for one model comparison, then the column's confirmed unit, then the name."""
    for value, source in ((override, FROM_USER), (column_unit, FROM_DATA_TAB)):
        if value and value.strip():
            return {"label": value.strip()[:30], "source": source}
    inferred = infer_unit(column)
    if inferred:
        return {"label": inferred, "source": FROM_NAME}
    return {"label": column, "source": UNKNOWN}


def wrap(unit: str) -> str:
    return f"({unit})" if "/" in unit or " per " in unit else unit


def per_unit(numerator: str, denominator: str) -> str:
    return f"{wrap(numerator)} per {wrap(denominator)}"


def axis_title(column: str, unit: str | None, source: str | None) -> str:
    """'temperature_celsius' with °C becomes 'Temperature (°C)'. Without a known unit the name is unchanged."""
    if not unit or source in (None, UNKNOWN):
        return column
    parts = _parts(column)
    if source == FROM_NAME:
        parts = parts[:-1]
    else:  # a confirmed unit replaces whatever unit-like ending the name has
        while len(parts) > 1 and (parts[-1].lower() in _UNIT_WORDS or parts[-1].isdigit()):
            parts = parts[:-1]
    name = " ".join(parts)
    return f"{name[:1].upper()}{name[1:]} ({unit})"


def column_title(column: str, column_meta: list[dict]) -> str:
    stored = next((c.get("unit") for c in column_meta if c["name"] == column), None)
    unit = resolve_unit(column, None, stored)
    return axis_title(column, unit["label"], unit["source"])


# ------------------------------------------------------------------ numbers

def _precision(value: float, digits: int) -> int:
    magnitude = abs(value)
    if 1000 <= magnitude < 1e15:  # keep every integer digit and two more, so timestamps stay readable
        digits = max(digits, math.floor(math.log10(magnitude)) + 3)
    return min(digits, 15)


def format_number(value, digits: int = 6) -> str:
    return "—" if value is None else f"{value:.{_precision(value, digits)}g}"


def format_group(values, digits: int = 6) -> list[str]:
    """Formats values shown together, adding digits until values that differ also look different."""
    precision = [None if v is None else _precision(v, digits) for v in values]
    while True:
        texts = ["—" if v is None else f"{v:.{p}g}" for v, p in zip(values, precision)]
        crowded = {
            i for i, a in enumerate(values) for j, b in enumerate(values)
            if i != j and a is not None and b is not None and texts[i] == texts[j]
            and not math.isclose(a, b, rel_tol=1e-12)  # rounding noise is not a difference
            and precision[i] < 15
        }
        if not crowded:
            return texts
        for i in crowded:
            precision[i] += 1


# ------------------------------------------------------------------ equations

def reference_x(x_min: float, x_max: float) -> float:
    """Where to place the intercept: 0, or the first x when the data lie far from zero."""
    return x_min if abs(x_min) > x_max - x_min else 0.0


def shifted(x0: float) -> str:
    if x0 == 0:
        return "x"
    return f"(x - {x0:.15g})" if x0 > 0 else f"(x + {-x0:.15g})"


def checked_equation(
    coefficients: list[float], write: Callable[[list[str]], str], evaluate: Callable[[list[float]], np.ndarray],
    predicted: np.ndarray, spread: float,
) -> str:
    """Adds digits until the printed numbers reproduce the fitted values to 1 part in 20,000 of y's range."""
    tolerance = 5e-5 * spread if spread > 0 else 1e-12 * max(float(np.max(np.abs(predicted))), 1.0)
    for digits in range(6, 18):
        texts = [f"{value:.{digits}g}" for value in coefficients]
        if float(np.max(np.abs(evaluate([float(t) for t in texts]) - predicted))) <= tolerance:
            break
    return write(texts)


def line_equation(slope: float, at_x0: float, x0: float, x: np.ndarray, predicted: np.ndarray, spread: float) -> str:
    return checked_equation(
        [at_x0, slope], lambda t: f"y = {t[0]} + ({t[1]})·{shifted(x0)}",
        lambda c: c[0] + c[1] * (x - x0), predicted, spread,
    )
