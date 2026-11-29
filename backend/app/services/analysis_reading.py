"""What LabMate may SAY about a fitted line, rate estimates and suspicious values.

Nothing here changes a calculation or a value. NOT SCIENTIFICALLY VALIDATED: no statistician or scientist
has reviewed these rules.

Principle: LabMate never says that a trend, or a difference between rates, is real. Every usual method for
that assumes readings that are independent of each other, and LabMate cannot check this (readings taken over
time usually are not). So a direction is only ever a description of the rows in hand. The checks below can
only take that description away; passing all of them earns nothing more.

Checks that withhold the description of a direction:
1. a possible placeholder value in either column;
2. curvature: a quadratic fits noticeably better (it leaves under half the residual variation, or the extra
   term passes a 1% partial F test while removing at least a tenth of that variation);
3. neighbouring residuals alike (lag-1 correlation above 0.5, 8 or more rows);
4. a weak straight fit (R² below 0.3; used only to hold back, never as a quality standard);
5. fragility: leaving out any single row removes the direction;
6. the usual 95% t interval for the slope includes zero. This assumes independent Gaussian errors with equal
   spread. Under those assumptions it excludes zero by chance about 5% of the time. With dependent readings
   it does so far more often, which is why passing it supports no claim.
"""

import copy
import math
import re

import numpy as np
import pandas as pd
from scipy import stats

CURVE_RATIO = 0.5  # the quadratic leaves less than this share of the straight line's residual variation
CURVE_ALPHA = 0.01
CURVE_MIN_GAIN = 0.10
CURVE_MIN_N, CURVE_MIN_DISTINCT = 6, 4
PATTERN_MIN_N, PATTERN_LAG1 = 8, 0.5
WEAK_R2 = 0.3
MAX_LISTED_ROWS = 20

NOT_REAL = (
    "This is the direction in this sample. It is not evidence of a real trend: LabMate cannot tell whether the "
    "readings are independent, it ran no significance test, and it says nothing about cause."
)
SLOPE_ONLY = (
    "The calculated slope is a number for these rows only; it is not evidence of a real trend and says nothing "
    "about cause."
)
UNREAD = (
    "No overall direction is described: this analysis was saved by an earlier version. Run the analysis again "
    "to apply the current checks, including the check for possible placeholder values. " + SLOPE_ONLY
)
UNCHECKED_PLACEHOLDERS = (
    "This analysis was saved before LabMate checked for possible placeholder values. Run it again."
)
UNCHECKED_MODELS = (
    "These models were saved by an earlier version, before the current warnings about curved, weak or suspicious "
    "data. Run the analysis again."
)
CURVE_NOTE = (
    "A curved (quadratic) fit describes these rows noticeably better than a straight line, so the relationship "
    "may be non-linear and may change direction. Inspect the chart before using the slope."
)
NO_COMPARISON = (
    "LabMate does not compare the two rates or say whether the real rates differ: it has no validated method for "
    "the uncertainty of their difference when readings may depend on each other. No statistical test of the "
    "difference was performed, so it cannot be called statistically significant, and overlapping or separate "
    "intervals are not such a test."
)
SPLIT_NOTE = "The split changes these estimates. Choose it from the research question before looking at the results."


# ---------------------------------------------------------------- possible placeholder values

_NINES = re.compile(r"9{2,}(?:\.9{1,3})?")  # 99, 999, 9999, 99.9, 999.99 ...


def _is_nines(value: float) -> bool:
    return bool(_NINES.fullmatch(f"{abs(value):.12g}"))


def _plain(value: float):
    return int(value) if float(value).is_integer() else float(value)


def placeholder_flags(df: pd.DataFrame, columns: list[str]) -> list[dict]:
    """Values that look like codes for "missing" or "invalid". They MAY be real: this only asks.

    A run of nines is flagged when it lies further from the other values than their whole spread, or is
    negative while all other values are not. -1 is flagged when it repeats and all other values are zero or
    more. Codes that are not nines or -1 (such as 0 or -1000), and codes inside the range of the data, are
    not detected.
    """
    found = []
    for column in columns:
        series = df[column].dropna()
        if series.empty:
            continue
        values = series.to_numpy(dtype=float)
        nines = np.array([_is_nines(v) for v in values])
        others = values[~nines]
        candidates = sorted(set(values[nines].tolist()))
        flagged = []
        for code in candidates:
            if others.size == 0:
                suspicious = code < 0
            else:
                low, high = float(others.min()), float(others.max())
                spread = high - low if high > low else max(abs(high), 1.0) * 0.5
                suspicious = code < low - spread or code > high + spread or (code < 0 and low >= 0)
            if suspicious:
                flagged.append(code)
        minus_one = values == -1
        rest = values[~minus_one]
        if minus_one.sum() >= 2 and rest.size and rest.min() >= 0:
            flagged.append(-1.0)
        for code in flagged:
            rows = [int(i) + 1 for i in series.index[values == code]]
            found.append({"column": column, "value": _plain(code), "count": len(rows),
                          "rows": rows[:MAX_LISTED_ROWS]})
    return found


def placeholder_message(flag: dict) -> str:
    listed = ", ".join(str(r) for r in flag["rows"]) + (", …" if flag["count"] > len(flag["rows"]) else "")
    return (
        f"Possible placeholder: '{flag['column']}' contains {flag['value']:.12g} in {flag['count']} row(s) (row(s) "
        f"{listed}). It may be a code for a missing or invalid reading, or a real measurement. What does it mean? "
        "LabMate has not changed it: it is included in every calculation. If it stands for a missing reading, "
        "correct your own file and upload it again."
    )


def placeholder_summary(flags: list[dict]) -> str | None:
    """One sentence to go in front of any summary of flagged columns."""
    if not flags:
        return None
    parts = "; ".join(f"{f['value']:.12g} in '{f['column']}' ({f['count']} row(s))" for f in flags[:8])
    return (
        f"Check first: possible placeholder values ({parts}) are included in these numbers. Say what they mean "
        "before relying on any summary."
    )


# ---------------------------------------------------------------- one straight line

def _curved(xs, ys, ss_res: float, ss_tot: float) -> bool:
    n = xs.size
    if n < CURVE_MIN_N or np.unique(xs).size < CURVE_MIN_DISTINCT or not ss_res > 1e-12 * ss_tot:
        return False
    quadratic = np.polynomial.Polynomial.fit(xs, ys, 2)
    ss_quad = float(np.sum((ys - quadratic(xs)) ** 2))
    if ss_quad < CURVE_RATIO * ss_res:
        return True
    gain = ss_res - ss_quad
    if gain < CURVE_MIN_GAIN * ss_res:
        return False
    return ss_quad <= 0 or gain / (ss_quad / (n - 3)) > stats.f.ppf(1 - CURVE_ALPHA, 1, n - 3)


def _lag1(xs, residuals) -> float:
    ordered = residuals[np.argsort(xs, kind="stable")]
    centred = ordered - ordered.mean()
    denominator = float(centred @ centred)
    return float(centred[1:] @ centred[:-1]) / denominator if denominator > 0 else 0.0


def _includes_zero(slope: float, stderr: float, dof: int) -> bool:
    return stderr > 0 and abs(slope) <= float(stats.t.ppf(0.975, dof)) * stderr


def _fragile_row(xs, residuals, slope: float, ss_res: float, row_numbers) -> int | None:
    """A row without which there would be no direction: the slope reverses, vanishes, or its interval takes
    in zero. Uses the closed leave-one-out formulas, so it stays fast for large files."""
    n = xs.size
    if n < 4:  # with three rows, two remain: no interval can be formed
        return None
    dx = xs - xs.mean()
    sxx = float(dx @ dx)
    leverage = 1 / n + dx**2 / sxx
    keep = 1 - leverage
    alone = keep <= 1e-12  # without this row every remaining x is the same
    if alone.any():
        return int(row_numbers[int(np.argmax(alone))])
    slopes = slope - dx * residuals / (sxx * keep)
    sse = np.maximum(ss_res - residuals**2 / keep, 0.0)
    sse = np.where(sse <= 1e-18 * max(ss_res, 1.0), 0.0, sse)
    sxx_left = sxx - dx**2 * n / (n - 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        errors = np.sqrt(sse / (n - 3) / sxx_left)
    bad = (np.sign(slopes) != np.sign(slope)) | ((errors > 0) & (np.abs(slopes) <= stats.t.ppf(0.975, n - 3) * errors))
    if not bad.any():
        return None
    candidates = np.flatnonzero(bad)
    worst = candidates[np.argmax(leverage[candidates] + np.abs(residuals[candidates]) / (np.abs(residuals).max() or 1))]
    return int(row_numbers[worst])


def assess(joined: pd.DataFrame, x: str, y: str, flags: list[dict]) -> dict:
    """`joined` holds the complete (x, y) rows. Returns {"reading", "notes", "curved", "weak"}."""
    xs, ys = joined[x].to_numpy(dtype=float), joined[y].to_numpy(dtype=float)
    n = int(xs.size)
    rows = joined.index.to_numpy() + 1
    mine = [f for f in flags if f["column"] in (x, y)]
    reasons = []
    for flag in mine:
        reasons.append(
            f"'{flag['column']}' contains a possible placeholder value ({flag['value']:.12g}, {flag['count']} row(s)). "
            "Until you say what it means, a line through these rows cannot be relied on."
        )
    if ys.max() == ys.min():
        if not reasons:
            statement = (
                f"Sample description only: in these {n} rows every recorded value of {y} is the same. " + NOT_REAL
            )
            return {"reading": _reading(True, "unchanged", statement, []), "notes": [], "curved": False,
                    "weak": False}
        return {"reading": _withheld(x, y, reasons), "notes": [], "curved": False, "weak": False}

    fit = stats.linregress(xs, ys)
    slope, stderr = float(fit.slope), float(fit.stderr)
    residuals = ys - (float(ys.mean()) + slope * (xs - float(xs.mean())))
    ss_res, ss_tot = float(residuals @ residuals), float(np.sum((ys - ys.mean()) ** 2))
    if ss_res <= 1e-18 * ss_tot:  # an exact line, apart from rounding
        ss_res, stderr, residuals = 0.0, 0.0, np.zeros_like(residuals)
    r_squared = 1 - ss_res / ss_tot
    curved = _curved(xs, ys, ss_res, ss_tot)
    weak = r_squared < WEAK_R2
    notes = []
    if curved:
        notes.append(CURVE_NOTE)
        reasons.append(
            "The rows curve, so one straight line does not describe them: the values may rise in one part and fall "
            "or level off in another."
        )
    if n >= PATTERN_MIN_N and ss_res > 0 and _lag1(xs, residuals) > PATTERN_LAG1:
        reasons.append(
            "Neighbouring readings lie on the same side of the line, a pattern a straight line misses. It also means "
            "the usual uncertainty calculation does not apply."
        )
    if weak:
        shown = f"R² {max(r_squared, 0):.2g}"
        notes.append(
            f"A straight line explains little of the variation in '{y}' ({shown}), so its slope says little. LabMate "
            "uses R² below 0.3 only to hold back descriptions; it is not a quality standard."
        )
        reasons.append(
            f"The straight line explains little of the variation ({shown}). LabMate treats R² below 0.3 only as a "
            "reason to withhold a description. It is not a quality standard, and a higher R² does not establish a "
            "real trend."
        )
    if abs(slope) * float(np.ptp(xs)) <= 1e-9 * float(np.ptp(ys)):
        reasons.append("The fitted slope is zero to within rounding.")
    else:
        row = _fragile_row(xs, residuals, slope, ss_res, rows)
        if row is not None:
            reasons.append(f"The result depends on single rows: without row {row} alone there would be no clear "
                           "direction.")
        if n >= 3 and _includes_zero(slope, stderr, n - 2):
            reasons.append(
                "The usual 95% interval for the slope includes zero, even assuming independent readings with equal "
                "scatter."
            )
    if reasons:
        return {"reading": _withheld(x, y, reasons), "notes": notes, "curved": curved, "weak": weak}
    way = "upward" if slope > 0 else "downward"
    statement = (
        f"Sample description only: in these {n} rows, the straight line fitted to {y} against {x} slopes {way}. "
        + NOT_REAL
    )
    return {"reading": _reading(True, way, statement, []), "notes": notes, "curved": curved, "weak": weak}


def _reading(described: bool, direction: str | None, statement: str, reasons: list[str]) -> dict:
    return {"described": described, "sample_direction": direction, "statement": statement, "reasons": reasons}


def _withheld(x: str, y: str, reasons: list[str]) -> dict:
    statement = f"No overall direction is described for {y} against {x}. {' '.join(reasons)} {SLOPE_ONLY}"
    return _reading(False, None, statement, reasons)


# ---------------------------------------------------------------- rates

def rate_statements(early: float, late: float, unit: str) -> list[str]:
    """Two estimates, listed and never ranked."""
    return [
        f"Estimated sample rates: early {early:.4g}, late {late:.4g} ({unit}), calculated from these rows.",
        NO_COMPARISON,
        SPLIT_NOTE,
    ]


# ---------------------------------------------------------------- analyses saved by earlier versions

def present_results(results: dict) -> dict:
    """Stored results as they may be shown or quoted. The stored record is not changed.

    Earlier versions saved a trend "direction" and sentences ranking the two rates. Neither is served.
    """
    shown = copy.deepcopy(results)
    old = "placeholder_flags" not in shown
    trend = shown.get("trend")
    if isinstance(trend, dict):
        trend.pop("direction", None)
        if trend.get("available") and "reading" not in trend:
            trend["reading"] = _reading(False, None, UNREAD, [])
    models = shown.get("models")
    if isinstance(models, dict):
        rates = models.get("rates")
        if isinstance(rates, dict):
            rates.pop("magnitude_ratio_early_to_late", None)
            rates.pop("difference_late_minus_early", None)
            first = (rates.get("statements") or [""])[0]
            if rates.get("available") and not first.startswith("Estimated sample rates"):
                rates["statements"] = rate_statements(
                    rates["early"]["rate"], rates["late"]["rate"], rates["unit"])
        comparison = models.get("comparison")
        if old and isinstance(comparison, dict) and UNCHECKED_MODELS not in comparison.get("statements", []):
            comparison["statements"] = [UNCHECKED_MODELS, *comparison.get("statements", [])]
    if old and isinstance(shown.get("quality"), dict):
        issues = shown["quality"].get("issues", [])
        if UNCHECKED_PLACEHOLDERS not in issues:
            shown["quality"]["issues"] = [UNCHECKED_PLACEHOLDERS, *issues]
    return shown


def is_finite_pair(joined: pd.DataFrame) -> bool:
    values = joined.to_numpy(dtype=float)
    return bool(values.size) and all(math.isfinite(v) for v in (float(np.ptp(values)), float(values.sum())))
