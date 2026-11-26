"""Builds chart-ready series directly from uploaded rows. Never synthesises data."""

import numpy as np
import pandas as pd

from ..errors import AppError
from .analysis_service import clean

MAX_POINTS = 2000
MAX_CATEGORIES = 40


def _error(message: str) -> AppError:
    return AppError(message, status=422, code="invalid_chart")


def _require(types: dict[str, str], name: str | None, role: str, numeric: bool) -> str:
    if not name or name not in types:
        raise _error(f"Choose a valid {role} column.")
    if numeric and types[name] != "numeric":
        raise _error(f"The {role} column '{name}' must be numeric for this chart.")
    return name


def build_chart(
    df: pd.DataFrame,
    column_meta: list[dict],
    chart_type: str,
    x: str | None,
    y: str | None = None,
    bins: int | None = None,
) -> dict:
    types = {c["name"]: c["type"] for c in column_meta}
    notes: list[str] = []

    if chart_type == "histogram":
        x = _require(types, x, "value", numeric=True)
        values = df[x].dropna().to_numpy()
        if values.size == 0:
            raise _error(f"'{x}' has no values to plot.")
        with np.errstate(over="ignore", invalid="ignore"):
            span = values.max() - values.min()
        if not np.isfinite(span):
            raise _error(f"The range of '{x}' is too large to bin. Rescale the units.")
        if bins is None:
            bins = int(np.clip(len(np.histogram_bin_edges(values, bins="auto")) - 1, 5, 40))
        counts, edges = np.histogram(values, bins=bins)
        points = [
            {"x": f"{edges[i]:.8g} – {edges[i + 1]:.8g}", "start": clean(edges[i]), "end": clean(edges[i + 1]), "y": int(c)}
            for i, c in enumerate(counts)
        ]
        notes.append(f"{values.size} values in {bins} equal-width bins. Each bin includes its left edge; the last also includes its right edge.")
        return {"type": chart_type, "x": x, "y": None, "x_label": x, "y_label": "Count", "points": points, "notes": notes}

    if chart_type == "bar":
        x = _require(types, x, "category (X)", numeric=False)
        y = _require(types, y, "value (Y)", numeric=True)
        if x == y:
            raise _error("X and Y must be different columns.")
        joined = df[[x, y]].dropna()
        if joined.empty:
            raise _error("There are no rows where both columns have values.")
        grouped = joined.groupby(x, sort=types[x] == "numeric")[y].agg(["mean", "count"])
        if len(grouped) > MAX_CATEGORIES:
            raise _error(
                f"'{x}' has {len(grouped)} distinct values; bar charts support up to {MAX_CATEGORIES}. "
                "Use a line or scatter chart instead."
            )
        points = [
            {"x": f"{k:.15g}" if isinstance(k, float) else str(k), "y": clean(row["mean"]), "n": int(row["count"])}
            for k, row in grouped.iterrows()
        ]
        if grouped["count"].max() > 1:
            notes.append(f"Bars show the MEAN of '{y}' for each '{x}' value; tooltips show n per bar.")
            y_label = f"Mean {y}"
        else:
            y_label = y
        return {"type": chart_type, "x": x, "y": y, "x_label": x, "y_label": y_label, "points": points, "notes": notes}

    if chart_type in ("line", "scatter"):
        x = _require(types, x, "X", numeric=True)
        y = _require(types, y, "Y", numeric=True)
        if x == y:
            raise _error("X and Y must be different columns.")
        joined = df[[x, y]].dropna()
        dropped = len(df) - len(joined)
        if joined.empty:
            raise _error("There are no rows where both columns have values.")
        if chart_type == "line":
            joined = joined.sort_values(x, kind="stable")
            if joined[x].duplicated().any():
                notes.append(f"'{x}' has repeated values; the line passes through each row in order.")
        if len(joined) > MAX_POINTS:
            total = len(joined)
            keep = np.unique(np.linspace(0, total - 1, MAX_POINTS).round().astype(int))
            joined = joined.iloc[keep]
            notes.append(f"Display shows {len(joined):,} evenly spaced rows of {total:,}. Statistics use all rows.")
        if dropped:
            notes.append(f"{dropped} row(s) with a missing X or Y value are not plotted.")
        points = [{"x": clean(a), "y": clean(b)} for a, b in joined.itertuples(index=False, name=None)]
        return {"type": chart_type, "x": x, "y": y, "x_label": x, "y_label": y, "points": points, "notes": notes}

    raise _error("Unsupported chart type. Use line, bar, scatter or histogram.")
