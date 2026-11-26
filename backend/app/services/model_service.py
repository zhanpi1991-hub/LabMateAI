"""Linear-versus-exponential comparison, residual diagnostics and early/late rate comparison.

Deterministic: NumPy and SciPy only, no AI. Nothing here performs a hypothesis test, and nothing
declares a model correct. Every refusal to calculate carries a reason that is shown to the user.
"""

import math
import re

import numpy as np
import pandas as pd
from scipy import optimize
from scipy import stats as scipy_stats

MIN_PAIRS = 6  # three-parameter model plus enough residual degrees of freedom for AICc
MIN_DISTINCT_X = 5
MIN_RATE_PAIRS = 3  # per interval, for a slope
MIN_RATE_PAIRS_CI = 5  # per interval, for a confidence interval
MIN_RATE_DISTINCT_X = 3
MIN_PATTERN_N = 8
MAX_PLOT_POINTS = 2000
CONFIDENCE = 0.95
# search range for k * (x range); outside it the decay rate cannot be identified from the data
K_SPAN_MIN, K_SPAN_MAX = 1e-3, 500.0

ASYMPTOTES = ("estimated", "zero")

MODEL_METHODS = {
    "linear_model": "Straight line y = intercept + slope * x by ordinary least squares.",
    "exponential_model": "Exponential decay y = C + A * exp(-k * (x - x0)) with x0 = smallest x, A > 0 and k > 0, "
    "by least squares on the original y scale (no log transform, so errors are comparable with the line). "
    "With a zero asymptote, C is fixed at 0 and every y must be positive. For each k, A and C are solved "
    "exactly; k is found by a bounded search.",
    "fit_metrics": "RMSE = sqrt(SSE / n). Residual standard error = sqrt(SSE / (n - p)). R-squared = 1 - SSE / SST. "
    "AICc is computed from SSE assuming independent, constant-variance Gaussian errors; only differences between "
    "models fitted to the same rows are meaningful.",
    "residual_screen": "Residual = actual - predicted. Pattern flags are rules of thumb (sign runs, lag-1 "
    "correlation, change in spread, large residuals), not statistical tests.",
    "rate_comparison": "Average rate in each interval = least-squares slope within that interval. Early: x <= split; "
    "late: x > split; no row is in both. 95% confidence intervals use Student's t with n - 2 degrees of freedom "
    "and assume a straight line within the interval with independent, constant-variance errors. The two rates are "
    "compared descriptively: no test of their difference is performed.",
}

_UNIT_SUFFIXES = {
    "seconds": "s", "second": "s", "sec": "s", "s": "s", "ms": "ms", "minutes": "min", "min": "min",
    "hours": "h", "h": "h", "days": "d", "celsius": "°C", "kelvin": "K", "fahrenheit": "°F",
    "m": "m", "cm": "cm", "mm": "mm", "km": "km", "kg": "kg", "g": "g", "grams": "g", "mg": "mg", "ml": "mL",
    "pa": "Pa", "kpa": "kPa", "volts": "V", "ph": "pH",
}


def clean(value, digits: int = 15):
    if value is None:
        return None
    value = float(value)
    return float(f"{value:.{digits}g}") if math.isfinite(value) else None


def infer_unit(column: str) -> str | None:
    """Reads a unit from a name suffix such as time_seconds. A hint only; users can override it."""
    parts = [p for p in re.split(r"[_\s\-()\[\]]+", column.lower()) if p]
    return _UNIT_SUFFIXES.get(parts[-1]) if len(parts) > 1 else None


def _unit(column: str, override: str | None) -> dict:
    if override and override.strip():
        return {"label": override.strip()[:30], "source": "entered by user"}
    inferred = infer_unit(column)
    if inferred:
        return {"label": inferred, "source": "inferred from column name"}
    return {"label": column, "source": "no unit known; column name shown"}


def _interval(estimate: float, se: float | None, dof: int) -> list | None:
    if se is None or dof < 1:
        return None
    half = float(scipy_stats.t.ppf(0.5 + CONFIDENCE / 2, dof)) * se
    return [clean(estimate - half), clean(estimate + half)]


def _parameter(name, label, value, se, dof, unit) -> dict:
    se = se if se is not None and math.isfinite(se) else None
    return {"name": name, "label": label, "value": clean(value), "std_error": clean(se),
            "ci95": _interval(value, se, dof), "unit": unit}


def _metrics(y: np.ndarray, predicted: np.ndarray, parameters: int) -> dict:
    n = y.size
    residuals = y - predicted
    sse = float(np.sum(residuals**2))
    sst = float(np.sum((y - y.mean()) ** 2))
    dof = n - parameters
    k = parameters + 1  # the error variance is also estimated
    # a numerically exact fit has no meaningful likelihood
    exact = sse <= 1e-14 * sst
    aicc = None if exact or n - k - 1 <= 0 else n * math.log(sse / n) + 2 * k + 2 * k * (k + 1) / (n - k - 1)
    return {
        "n": int(n),
        "parameter_count": parameters,
        "sse": clean(sse),
        "rmse": clean(math.sqrt(sse / n)),
        "residual_std_error": clean(math.sqrt(sse / dof)) if dof > 0 else None,
        "r_squared": clean(1 - sse / sst, 12) if sst > 0 else None,
        "aicc": clean(aicc),
    }


def fit_linear(x: np.ndarray, y: np.ndarray, units: tuple[str, str]) -> tuple[dict, np.ndarray]:
    fit = scipy_stats.linregress(x, y)
    predicted = fit.slope * x + fit.intercept
    dof = x.size - 2
    parameters = [
        _parameter("slope", "Slope", fit.slope, float(fit.stderr), dof, f"{units[1]} per {units[0]}"),
        _parameter("intercept", "Intercept (at x = 0)", fit.intercept, float(fit.intercept_stderr), dof, units[1]),
    ]
    return {
        "available": True,
        "equation": f"y = {fit.intercept:.6g} + ({fit.slope:.6g})·x",
        "parameters": parameters,
        "notes": [],
    } | _metrics(y, predicted, 2), predicted


def _unavailable(reason: str) -> tuple[dict, None]:
    return {"available": False, "reason": reason}, None


def fit_exponential(x: np.ndarray, y: np.ndarray, asymptote: str, units: tuple[str, str]):
    """Returns (summary, predictions) or ({available: False, reason}, None)."""
    if x.size < MIN_PAIRS:
        return _unavailable(f"The exponential fit needs at least {MIN_PAIRS} complete (x, y) rows; there are {x.size}.")
    if np.unique(x).size < MIN_DISTINCT_X:
        return _unavailable(f"The exponential fit needs at least {MIN_DISTINCT_X} different x values.")
    if np.ptp(y) == 0:
        return _unavailable("y is constant, so there is no decay to fit.")
    if asymptote == "zero" and np.any(y <= 0):
        count = int(np.sum(y <= 0))
        return _unavailable(
            f"A decay towards zero, y = A·exp(-k·x), requires every y to be positive; {count} value(s) are zero "
            "or negative. No values were removed or shifted. If the data approach a non-zero level, choose "
            "'estimated asymptote'."
        )

    x0 = float(x.min())
    span = float(x.max() - x0)
    u = (x - x0) / span  # 0..1, which keeps the search well scaled for any x units or offsets
    offset = asymptote == "estimated"

    def solve(q: float):
        basis = np.exp(-q * u)
        design = np.column_stack([np.ones_like(u), basis]) if offset else basis[:, None]
        coefficients = np.linalg.lstsq(design, y, rcond=None)[0]
        c, a = (coefficients[0], coefficients[1]) if offset else (0.0, coefficients[0])
        residuals = y - (c + a * basis)
        return float(residuals @ residuals), float(c), float(a)

    grid = np.geomspace(K_SPAN_MIN, K_SPAN_MAX, 121)
    errors = [solve(q)[0] for q in grid]
    best = int(np.argmin(errors))
    if best == 0:
        return _unavailable(
            "The decay rate cannot be identified: over this x range the best exponential is indistinguishable "
            "from a straight line, or the data do not level off. Collect data over a wider range."
        )
    # if over 99% of the decay happens before the second x value, faster rates fit about equally well
    second_x = float(np.unique(u)[1])
    if best == len(grid) - 1 or grid[best] * second_x > math.log(100):
        return _unavailable(
            "The best fit drops almost instantly compared with the x spacing, so the decay rate cannot be "
            "identified. Sample more closely at the start."
        )
    result = optimize.minimize_scalar(
        lambda log_q: solve(math.exp(log_q))[0],
        bounds=(math.log(grid[best - 1]), math.log(grid[best + 1])),
        method="bounded",
        options={"xatol": 1e-10},
    )
    q = math.exp(float(result.x))
    sse, c, a = solve(q)
    if not all(map(math.isfinite, (sse, c, a))):
        return _unavailable("The values are too large to fit reliably. Rescale the units.")
    if a <= 0:
        return _unavailable(
            "The data do not follow exponential decay (the fitted amplitude is not positive). "
            "Rising and growth curves are not covered by this model."
        )

    k = q / span
    basis = np.exp(-q * u)
    predicted = c + a * basis
    count = 3 if offset else 2
    dof = x.size - count

    # asymptotic standard errors from the Jacobian, computed in scaled units (C, A, q) for stability
    columns = ([np.ones_like(u)] if offset else []) + [basis, -a * u * basis]
    jacobian = np.column_stack(columns)
    errors_se: list[float | None] = [None] * count
    notes: list[str] = []
    if np.linalg.matrix_rank(jacobian) == count and dof > 0:
        covariance = (sse / dof) * np.linalg.inv(jacobian.T @ jacobian)
        errors_se = [math.sqrt(v) if v >= 0 else None for v in np.diag(covariance)]
    else:
        notes.append("Parameter uncertainty could not be estimated for this fit.")
    se_c = errors_se[0] if offset else None
    se_a, se_q = errors_se[-2], errors_se[-1]
    se_k = None if se_q is None else se_q / span
    if se_k is not None and se_k > 0.5 * k:
        notes.append("The decay rate is poorly constrained: its standard error exceeds half its value.")
    if q < 0.5:
        notes.append(
            "The data cover only a small part of the decay, so the asymptote and rate depend strongly on "
            "extrapolation beyond the measurements."
        )

    x_unit, y_unit = units
    parameters = []
    if offset:
        parameters.append(_parameter("C", "Asymptote C", c, se_c, dof, y_unit))
    parameters += [
        _parameter("A", "Amplitude A (at x0)", a, se_a, dof, y_unit),
        _parameter("k", "Decay rate k", k, se_k, dof, f"per {x_unit}"),
    ]
    prefix = f"{c:.6g} + " if offset else ""
    shift = "x" if x0 == 0 else f"(x - {x0:.15g})"
    return {
        "available": True,
        "asymptote": asymptote,
        "equation": f"y = {prefix}{a:.6g}·exp(-{k:.6g}·{shift})",
        "x0": clean(x0),
        "time_constant": clean(1 / k),
        "half_life": clean(math.log(2) / k),
        "parameters": parameters,
        "notes": notes,
    } | _metrics(y, predicted, count), predicted


def _longest_streaks(signs: np.ndarray) -> list[tuple[int, int]]:
    """(start, length) of each run of equal sign."""
    edges = np.flatnonzero(np.diff(signs)) + 1
    starts = np.concatenate([[0], edges])
    ends = np.concatenate([edges, [signs.size]])
    return [(int(s), int(e - s)) for s, e in zip(starts, ends)]


def diagnose_residuals(x: np.ndarray, residuals: np.ndarray, rows: np.ndarray, rse: float | None,
                       scale: float = 0.0) -> dict:
    """Screens residuals ordered by x. Rules of thumb that prompt a closer look, not tests."""
    n = residuals.size
    result = {"screened": False, "flags": [], "highlight_rows": [], "runs": None, "expected_runs": None,
              "lag1_correlation": None, "longest_streak": None}
    if n < MIN_PATTERN_N:
        return result | {"reason": f"Pattern screening needs at least {MIN_PATTERN_N} residuals."}
    if np.max(np.abs(residuals)) <= 1e-9 * scale:
        return result | {"reason": "Residuals are zero apart from rounding, so there is no pattern to screen."}

    order = np.argsort(x, kind="stable")
    r, r_rows = residuals[order], rows[order]
    signs = np.where(r >= 0, 1, -1)
    streaks = _longest_streaks(signs)
    positive = int(np.sum(signs > 0))
    negative = n - positive
    expected = 2 * positive * negative / n + 1
    centred = r - r.mean()
    denominator = float(centred @ centred)
    lag1 = float(centred[1:] @ centred[:-1]) / denominator if denominator > 0 else 0.0
    longest = max(length for _, length in streaks)

    flags, highlight = [], set()
    if len(streaks) <= max(2.0, 0.6 * expected):
        flags.append({
            "code": "long_runs",
            "message": f"Residuals stay on one side of zero for long stretches ({len(streaks)} sign runs, about "
            f"{expected:.0f} expected for patternless residuals). The model may be missing curvature or a trend.",
        })
        threshold = max(4, math.ceil(n / 5))
        for start, length in streaks:
            if length >= threshold:
                highlight.update(int(v) for v in r_rows[start : start + length][:200])
    if lag1 > 0.5:
        flags.append({
            "code": "neighbour_correlation",
            "message": f"Neighbouring residuals are alike (lag-1 correlation {lag1:.2f}). Errors may not be "
            "independent, which would make the stated uncertainties too narrow.",
        })
    if n >= 12:
        half = n // 2
        spread = [float(np.sqrt(np.mean(part**2))) for part in (r[:half], r[-half:])]
        if min(spread) > 0 and max(spread) / min(spread) > 3:
            where = "lower" if spread[0] > spread[1] else "higher"
            flags.append({
                "code": "changing_spread",
                "message": f"Residual spread is much larger at {where} x values. A single error size may not "
                "describe all the data.",
            })
    if rse:
        large = np.flatnonzero(np.abs(r) > 3 * rse)
        if large.size:
            listed = ", ".join(str(int(v)) for v in r_rows[large][:5])
            flags.append({"code": "large_residual",
                          "message": f"Residual(s) larger than 3 residual standard errors at row(s) {listed}. "
                          "Check these records; do not delete them without a documented reason."})
            highlight.update(int(v) for v in r_rows[large][:200])
    return {
        "screened": True, "flags": flags, "highlight_rows": sorted(highlight), "runs": len(streaks),
        "expected_runs": clean(expected, 4), "lag1_correlation": clean(lag1, 4), "longest_streak": longest,
    }


def _comparison(linear: dict, exponential: dict, x: np.ndarray) -> dict:
    scope = (
        "This compares how closely two candidate models describe these rows over x from "
        f"{x.min():.6g} to {x.max():.6g}. It does not show that either model is correct, that no other model "
        "would describe them as well, or that either holds outside this range."
    )
    if not exponential["available"]:
        return {"available": False, "statements": [scope], "delta_aicc": None, "rmse_ratio": None}

    statements = []
    lin_rmse, exp_rmse = linear["rmse"], exponential["rmse"]
    statements.append(f"RMSE on these rows: linear {lin_rmse:.4g}, exponential {exp_rmse:.4g}.")
    if exponential["parameter_count"] > linear["parameter_count"]:
        statements.append(
            "The exponential model has one more fitted parameter, which alone allows a closer fit. Residual "
            "standard error and AICc account for this; RMSE and R-squared do not."
        )
    delta = None
    if linear["aicc"] is not None and exponential["aicc"] is not None:
        delta = exponential["aicc"] - linear["aicc"]
        if abs(delta) < 2:
            statements.append(f"AICc differs by only {abs(delta):.1f}: this diagnostic does not separate the two models.")
        else:
            lower = "exponential" if delta < 0 else "linear"
            statements.append(
                f"AICc is lower for the {lower} model by {abs(delta):.1f}, under its assumption of independent, "
                "constant-variance Gaussian errors."
            )
    else:
        statements.append("AICc is not defined for at least one fit (too few rows, or an exact fit).")
    statements.append(scope)
    ratio = lin_rmse / exp_rmse if exp_rmse and exp_rmse > 1e-12 * max(lin_rmse, 1e-300) else None
    return {"available": True, "statements": statements, "delta_aicc": clean(delta), "rmse_ratio": clean(ratio, 6)}


def _interval_rate(x: np.ndarray, y: np.ndarray, label: str, definition: str) -> dict:
    n = int(x.size)
    distinct = int(np.unique(x).size)
    out = {"label": label, "definition": definition, "n": n, "distinct_x": distinct,
           "x_start": clean(x.min()) if n else None, "x_end": clean(x.max()) if n else None,
           "rate": None, "intercept": None, "std_error": None, "ci95": None, "ci_reason": None,
           "available": False}
    if n < MIN_RATE_PAIRS or distinct < MIN_RATE_DISTINCT_X:
        return out | {"reason": f"A rate needs at least {MIN_RATE_PAIRS} rows with {MIN_RATE_DISTINCT_X} different x "
                      f"values in the interval; this one has {n} row(s) with {distinct}."}
    fit = scipy_stats.linregress(x, y)
    if np.ptp(y) == 0:
        return out | {"available": True, "rate": 0.0, "intercept": clean(y[0]),
                      "ci_reason": "y is constant in this interval."}
    if not math.isfinite(fit.slope):
        return out | {"reason": "The values are too large to fit reliably."}
    out |= {"available": True, "rate": clean(fit.slope), "intercept": clean(fit.intercept),
            "std_error": clean(fit.stderr)}
    residuals = y - (fit.slope * x + fit.intercept)
    if n < MIN_RATE_PAIRS_CI:
        out["ci_reason"] = f"No interval is given for fewer than {MIN_RATE_PAIRS_CI} rows."
    elif np.max(np.abs(residuals)) <= 1e-9 * float(np.ptp(y)):
        out["ci_reason"] = "The points lie exactly on a line, so scatter cannot be used to estimate uncertainty."
    else:
        out["ci95"] = _interval(float(fit.slope), float(fit.stderr), n - 2)
    return out


def compare_rates(x: np.ndarray, y: np.ndarray, split: float | None, units: tuple[str, str]) -> dict:
    x_min, x_max = float(x.min()), float(x.max())
    chosen = split is not None
    split = float(split) if chosen else (x_min + x_max) / 2
    base = {"split": clean(split), "split_source": "entered by user" if chosen else "midpoint of the x range",
            "unit": f"{units[1]} per {units[0]}", "statements": [], "available": False}
    if not x_min < split < x_max:
        return base | {"reason": f"The split must lie between {x_min:.6g} and {x_max:.6g}."}
    early_mask = x <= split
    early = _interval_rate(x[early_mask], y[early_mask], "Early interval", f"x ≤ {split:.15g}")
    late = _interval_rate(x[~early_mask], y[~early_mask], "Late interval", f"x > {split:.15g}")
    result = base | {"early": early, "late": late}
    if not (early["available"] and late["available"]):
        return result | {"reason": (early if not early["available"] else late).get("reason")}

    first, second = early["rate"], late["rate"]
    unit = base["unit"]
    statements = [f"Estimated average rate: early {first:.4g}, late {second:.4g} ({unit})."]
    ratio = None
    if first * second > 0:
        ratio = abs(first) / abs(second)
        if math.isclose(ratio, 1, rel_tol=1e-9):
            statements.append("The two estimated rates are the same size.")
        else:
            bigger, factor = ("early", ratio) if ratio > 1 else ("late", 1 / ratio)
            statements.append(f"The estimated rate of change is larger in size in the {bigger} interval "
                              f"(about {factor:.2f} times).")
    elif first * second < 0:
        statements.append("The estimated rates have opposite signs, so a size ratio would be misleading.")
    else:
        statements.append("At least one estimated rate is zero, so no size ratio is given.")
    statements.append(
        "This is a description of these rows. No statistical test of the difference was performed, so it cannot be "
        "called statistically significant. Overlapping or separate confidence intervals are not such a test."
    )
    statements.append(
        "The split changes the rates. Choose it from the research question before looking for the largest difference."
    )
    return result | {"available": True, "difference_late_minus_early": clean(second - first),
                     "magnitude_ratio_early_to_late": clean(ratio, 6), "statements": statements}


def build_models(
    df: pd.DataFrame, x: str, y: str, *, asymptote: str = "estimated", split: float | None = None,
    x_unit: str | None = None, y_unit: str | None = None,
) -> dict:
    """Everything is computed from the same complete (x, y) rows."""
    joined = df[[x, y]].dropna()
    xs, ys = joined[x].to_numpy(dtype=float), joined[y].to_numpy(dtype=float)
    rows = joined.index.to_numpy() + 1
    unit_x, unit_y = _unit(x, x_unit), _unit(y, y_unit)
    units = (unit_x["label"], unit_y["label"])
    result = {
        "x": x, "y": y, "n": int(xs.size), "units": {"x": unit_x, "y": unit_y},
        "settings": {"asymptote": asymptote, "split": split,
                     "x_unit": (x_unit or "").strip() or None, "y_unit": (y_unit or "").strip() or None},
        "methods": MODEL_METHODS,
    }
    if xs.size < 3 or np.unique(xs).size < 2:
        return result | {"available": False, "reason": "Model comparison needs at least 3 complete rows with varying x."}

    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        if not (math.isfinite(float(np.ptp(xs))) and math.isfinite(float(np.sum((ys - ys.mean()) ** 2)))):
            return result | {"available": False, "reason": "The values are too large to fit reliably. Rescale the units."}
        linear, linear_pred = fit_linear(xs, ys, units)
        if not (math.isfinite(float(np.sum(linear_pred))) and linear["sse"] is not None):
            return result | {"available": False, "reason": "The values are too large to fit reliably. Rescale the units."}
        exponential, exponential_pred = fit_exponential(xs, ys, asymptote, units)
        rates = compare_rates(xs, ys, split, units)

    y_range = float(np.ptp(ys))
    predictions = {"linear": linear_pred, "exponential": exponential_pred}
    residuals = {
        name: diagnose_residuals(xs, ys - pred, rows, summary["residual_std_error"], y_range)
        for (name, pred), summary in zip(predictions.items(), (linear, exponential))
        if pred is not None
    }

    order = np.argsort(xs, kind="stable")
    shown = order
    if order.size > MAX_PLOT_POINTS:
        keep = np.unique(np.linspace(0, order.size - 1, MAX_PLOT_POINTS).round().astype(int))
        shown = order[keep]
    points = [
        {"row": int(rows[i]), "x": clean(xs[i]), "actual": clean(ys[i])}
        | {f"{name}_predicted": clean(pred[i]) for name, pred in predictions.items() if pred is not None}
        for i in shown
    ]
    return result | {
        "available": True,
        "x_min": clean(xs.min()), "x_max": clean(xs.max()),
        "linear": linear, "exponential": exponential,
        "comparison": _comparison(linear, exponential, xs),
        "residuals": residuals,
        "rates": rates,
        "points": points,
        "points_shown": len(points),
    }


def summary_for_ai(models: dict | None) -> dict | None:
    """Model results without any row-level data, for AI prompts and report context."""
    if not models or not models.get("available"):
        return None if not models else {"available": False, "reason": models.get("reason")}
    return {
        "x": models["x"], "y": models["y"], "n": models["n"], "units": models["units"],
        "linear": models["linear"], "exponential": models["exponential"], "model_comparison": models["comparison"],
        "residual_pattern_flags": {
            name: [f["message"].split(" at row(s)")[0] for f in d["flags"]] if d["screened"] else d.get("reason")
            for name, d in models["residuals"].items()
        },
        "early_late_rates": models["rates"],
    }
