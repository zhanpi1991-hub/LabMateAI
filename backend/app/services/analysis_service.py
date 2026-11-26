"""Deterministic statistics. Nothing in this module calls an AI model."""

import math
import re

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from ..errors import AppError
from .model_service import build_models

IQR_MULTIPLIER = 1.5
MIN_N_OUTLIERS = 4
MIN_N_CORRELATION = 3
MIN_N_TREND = 3
SMALL_SAMPLE = 10
WEAK_FIT_R2 = 0.3
_TIME_WORDS = {"time", "t", "elapsed", "day", "days", "date", "second", "seconds", "minute", "minutes",
               "hour", "hours", "week", "weeks", "month", "months", "year", "years"}
_ID_NAMES = {"id", "index", "row", "no", "number", "obs", "observation", "trial", "run", "sample",
             "replicate", "subject", "participant", "trial_number", "run_number", "row_number",
             "sample_number", "replicate_number"}

METHODS = {
    "descriptive": "pandas/NumPy. Standard deviation is the sample standard deviation (ddof = 1). "
    "Quartiles use linear interpolation. Missing values are excluded per column.",
    "outliers": f"Tukey fences: a value is flagged if it is below Q1 - {IQR_MULTIPLIER} x IQR or above "
    f"Q3 + {IQR_MULTIPLIER} x IQR (needs at least {MIN_N_OUTLIERS} values). Flagged values are NOT "
    "removed. On data with a strong trend, this per-column rule may miss points that deviate from the trend.",
    "correlation": "Pearson (linear) and Spearman (monotonic, rank-based) coefficients on pairwise-complete "
    "rows. Correlation does not establish causation.",
    "trend": "Ordinary least-squares straight line y = slope * x + intercept (SciPy linregress) on rows where "
    "both values exist. A quadratic fit is compared only to screen for curvature.",
    "significance": "No hypothesis tests or p-values are computed, so no statement of statistical "
    "significance can be made. Confidence intervals, where shown, describe estimation uncertainty under "
    "stated assumptions and are not used to claim that anything differs.",
}


def clean(value, digits: int = 15):
    """Convert NumPy scalars to JSON-safe floats rounded to significant digits."""
    if value is None:
        return None
    value = float(value)
    if not math.isfinite(value):
        return None
    return float(f"{value:.{digits}g}")


def describe_column(series: pd.Series) -> dict:
    values = series.dropna()
    n = int(values.size)
    result = {"count": n, "missing": int(series.size - n)}
    if n == 0:
        return result | {k: None for k in ("mean", "median", "std", "min", "max", "q1", "q3", "iqr")}
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    constant = values.min() == values.max()  # avoids floating-point noise such as SD = 1.5e-17
    return result | {
        "mean": clean(values.min() if constant else values.mean()),
        "median": clean(values.median()),
        "std": (0.0 if constant else clean(values.std(ddof=1))) if n > 1 else None,
        "min": clean(values.min()),
        "max": clean(values.max()),
        "q1": clean(q1),
        "q3": clean(q3),
        "iqr": clean(q3 - q1),
    }


def detect_outliers(series: pd.Series) -> dict:
    values = series.dropna()
    if values.size < MIN_N_OUTLIERS:
        return {"evaluated": False, "reason": f"Fewer than {MIN_N_OUTLIERS} values.", "points": []}
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    iqr = q3 - q1
    if iqr == 0:
        return {
            "evaluated": False,
            "reason": "Interquartile range is zero, so the IQR rule is not informative.",
            "points": [],
        }
    low, high = q1 - IQR_MULTIPLIER * iqr, q3 + IQR_MULTIPLIER * iqr
    flagged = values[(values < low) | (values > high)]
    return {
        "evaluated": True,
        "lower_fence": clean(low),
        "upper_fence": clean(high),
        "total": int(flagged.size),
        # row numbers are 1-based data rows (header excluded)
        "points": [{"row": int(i) + 1, "value": clean(v)} for i, v in flagged.head(50).items()],
    }


def _coefficient(frame: pd.DataFrame, method: str) -> float | None:
    if len(frame) < MIN_N_CORRELATION or frame.iloc[:, 0].nunique() < 2 or frame.iloc[:, 1].nunique() < 2:
        return None
    a, b = frame.iloc[:, 0].to_numpy(), frame.iloc[:, 1].to_numpy()
    fn = scipy_stats.pearsonr if method == "pearson" else scipy_stats.spearmanr
    return clean(fn(a, b).statistic, 12)


def correlations(df: pd.DataFrame, columns: list[str]) -> dict:
    pairs = []
    for i, a in enumerate(columns):
        for b in columns[i + 1 :]:
            joined = df[[a, b]].dropna()
            pairs.append(
                {
                    "a": a,
                    "b": b,
                    "n": int(len(joined)),
                    "pearson": _coefficient(joined, "pearson"),
                    "spearman": _coefficient(joined, "spearman"),
                }
            )
    return {"columns": columns, "pairs": pairs}


def linear_trend(df: pd.DataFrame, x: str, y: str) -> dict:
    joined = df[[x, y]].dropna()
    base = {"x": x, "y": y, "n": int(len(joined)), "distinct_pairs": int(len(joined.drop_duplicates()))}
    if len(joined) < MIN_N_TREND:
        return base | {"available": False, "reason": f"Needs at least {MIN_N_TREND} complete rows."}
    xs, ys = joined[x].to_numpy(), joined[y].to_numpy()
    if np.unique(xs).size < 2:
        return base | {"available": False, "reason": f"'{x}' is constant."}

    constant_y = ys.max() == ys.min()
    with np.errstate(over="ignore", invalid="ignore"):  # overflow is detected explicitly below
        fit = scipy_stats.linregress(xs, ys)
        if constant_y:
            slope, intercept, stderr = 0.0, float(ys[0]), 0.0
        else:
            slope, intercept, stderr = float(fit.slope), float(fit.intercept), float(fit.stderr)
        residuals = ys - (slope * xs + intercept)
        ss_res = float(np.sum(residuals**2))
        ss_tot = float(np.sum((ys - ys.mean()) ** 2))
    if not all(math.isfinite(v) for v in (slope, intercept, ss_res, ss_tot)):
        return base | {"available": False, "reason": "The values are too large to fit a line reliably. Rescale the units."}
    r_squared = None if constant_y or not ss_tot > 0 else 1 - ss_res / ss_tot

    notes = []
    if r_squared is not None and len(joined) >= 6 and np.unique(xs).size >= 4:
        quadratic = np.polynomial.Polynomial.fit(xs, ys, 2)
        ss_quad = float(np.sum((ys - quadratic(xs)) ** 2))
        # screen only: quadratic removes most of the remaining residual variance
        if ss_res > 1e-12 * ss_tot and ss_quad < 0.5 * ss_res:
            notes.append(
                "A curved (quadratic) fit leaves less than half the residual variation of the straight "
                "line, so the relationship may be non-linear. Inspect the chart before using the slope."
            )
    # a change over the whole x range that is only rounding noise is not a direction
    change = slope * float(xs.max() - xs.min())
    if constant_y or abs(change) <= 1e-9 * float(ys.max() - ys.min()):
        direction = "flat"
    else:
        direction = "increasing" if slope > 0 else "decreasing"

    weak = r_squared is not None and r_squared < WEAK_FIT_R2
    if weak:
        notes.append(
            f"A straight line explains only {max(r_squared, 0):.1%} of the variation in '{y}', so the fitted "
            "direction should not be read as a reliable trend."
        )
    if len(joined) < SMALL_SAMPLE:
        notes.append(f"Only {len(joined)} complete pairs: the slope, R² and correlation are very unstable.")

    return base | {
        "available": True,
        "slope": clean(slope),
        "intercept": clean(intercept),
        "slope_stderr": clean(stderr),
        "r_squared": clean(r_squared, 12),
        "weak_fit": weak,
        "residual_std": clean(np.sqrt(ss_res / (len(joined) - 2))),
        "direction": direction,
        "x_min": clean(xs.min()),
        "x_max": clean(xs.max()),
        "notes": notes,
    }


def _is_time(name: str) -> bool:
    # only the leading word counts: "time_s" is a time axis, "reaction_time_ms" is a measurement
    words = [w for w in re.split(r"[^a-z]+", name.lower()) if w]
    return bool(words) and words[0] in _TIME_WORDS


def _is_identifier(name: str) -> bool:
    key = re.sub(r"[^a-z]+", "_", name.lower()).strip("_")
    return key in _ID_NAMES or key.endswith("_id")


def _default_trend_axes(columns: list[str]) -> tuple[str, str, str | None] | None:
    """Returns (x, y, note). Names are only a hint, so a guess is always disclosed."""
    candidates = [c for c in columns if not _is_identifier(c)]
    if len(candidates) < 2:
        return None
    time_like = next((c for c in candidates if _is_time(c)), None)
    x = time_like or candidates[0]
    y = next(c for c in candidates if c != x)
    note = None if time_like else (
        f"Axes were chosen automatically from column order (X = '{x}'). Check that X is your independent "
        "variable, or choose Trend X and Trend Y yourself."
    )
    return x, y, note


def run_analysis(
    df: pd.DataFrame,
    column_meta: list[dict],
    *,
    columns: list[str] | None = None,
    x: str | None = None,
    y: str | None = None,
) -> tuple[dict, dict]:
    numeric = [c["name"] for c in column_meta if c["type"] == "numeric"]
    if not numeric:
        raise AppError(
            "This dataset has no numeric columns, so numeric statistics cannot be calculated.",
            status=422,
            code="no_numeric_columns",
        )
    selected = list(dict.fromkeys(columns)) if columns else numeric
    for name in [*selected, *(v for v in (x, y) if v)]:
        if name not in numeric:
            raise AppError(f"'{name}' is not a numeric column in this dataset.", status=422, code="invalid_column")
    if (x is None) != (y is None):
        raise AppError("Choose both X and Y for the trend, or neither.", status=422, code="invalid_column")
    if x and x == y:
        raise AppError("X and Y must be different columns.", status=422, code="invalid_column")

    statistics = {name: describe_column(df[name]) for name in selected}

    axes = (x, y, None) if x else _default_trend_axes(selected)
    trend = linear_trend(df, axes[0], axes[1]) if axes else None
    if trend:
        trend["auto_axes"] = not x
        if axes[2] and trend["available"]:
            trend["notes"].insert(0, axes[2])

    duplicate_mask = df.duplicated(keep="first")
    duplicate_count = int(duplicate_mask.sum())
    missing_by_column = {c["name"]: c["missing"] for c in column_meta if c["missing"]}
    outliers = {name: detect_outliers(df[name]) for name in selected}

    issues = []
    for name, count in missing_by_column.items():
        issues.append(f"'{name}' has {count} missing value(s) out of {len(df)} rows.")
    if duplicate_count:
        issues.append(f"{duplicate_count} row(s) exactly duplicate an earlier row. They were kept in all calculations.")
    for name, result in outliers.items():
        if result.get("total"):
            issues.append(f"'{name}' has {result['total']} value(s) outside the IQR fences.")
    if len(df) < SMALL_SAMPLE:
        issues.append(f"Small dataset ({len(df)} rows): estimates are very sensitive to individual values.")
    for name, summary in statistics.items():
        if summary["count"] > 1 and summary["min"] == summary["max"]:
            issues.append(f"'{name}' is constant.")

    results = {
        "row_count": int(len(df)),
        "numeric_columns": selected,
        "correlation": correlations(df, selected) if len(selected) > 1 else None,
        "trend": trend,
        "models": build_models(df, axes[0], axes[1]) if trend and trend["available"] else None,
        "outliers": outliers,
        "quality": {
            "missing_by_column": missing_by_column,
            "duplicate_rows": duplicate_count,
            "duplicate_row_numbers": [int(i) + 1 for i in df.index[duplicate_mask][:50]],
            "issues": issues,
        },
        "methods": METHODS,
    }
    return statistics, results
