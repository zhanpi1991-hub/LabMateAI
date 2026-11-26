"""Strict CSV ingestion. Uploaded content is only ever parsed as text, never executed.

Parsing rules (documented in README):
  * UTF-8 (BOM allowed); falls back to Windows-1252 with a warning.
  * Delimiter: comma, semicolon or tab, detected from the header line.
  * Every non-blank row must have exactly as many fields as the header.
  * Rows whose cells are all empty (common in spreadsheet exports) are skipped and reported.
  * A column is numeric only if EVERY non-missing value is a finite number.
    Mixed columns stay text and are reported; values are never silently coerced.
"""

import csv
import io
import math
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import Settings
from ..errors import AppError

# Case-sensitive on purpose: "Na" is sodium and "None" is a common name for a control group.
MISSING_TOKENS = {"", "NA", "N/A", "n/a", "NaN", "nan", "NAN", "null", "NULL", "#N/A"}
_DECIMAL_COMMA = re.compile(r"^[+-]?\d+(,\d+)?$")
MAX_CELL_CHARS = 2000


def _invalid(message: str, details=None) -> AppError:
    return AppError(message, status=422, code="invalid_csv", details=details)


@dataclass
class ParsedCSV:
    frame: pd.DataFrame  # numeric columns are float64, others are str/None
    columns: list[dict]
    warnings: list[str]


def decode(raw: bytes) -> tuple[str, list[str]]:
    if not raw.strip():
        raise _invalid("The file is empty.")
    if b"\x00" in raw:
        raise _invalid(
            "The file looks binary (or UTF-16 encoded), not a plain-text CSV. "
            "Export it as 'CSV UTF-8' and try again."
        )
    try:
        return raw.decode("utf-8-sig"), []
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1252"), [
                "File was not valid UTF-8; it was read as Windows-1252. Check special characters."
            ]
        except UnicodeDecodeError:
            raise _invalid("Could not decode the file. Please save it as UTF-8 CSV.")


def _detect_delimiter(text: str) -> str:
    header = text.lstrip("\r\n").split("\n", 1)[0].rstrip("\r")

    def fields(delimiter: str) -> int:  # quote-aware: '"mass, g";volume' is two ';' fields
        try:
            return len(next(csv.reader([header], delimiter=delimiter, strict=True)))
        except (csv.Error, StopIteration):
            return 0

    counts = {d: fields(d) for d in (",", ";", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 1 else ","


def _to_number(value: str) -> float | None:
    if "_" in value:  # float() accepts "1_000"; a data file should not
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def parse_csv(raw: bytes, settings: Settings) -> ParsedCSV:
    text, warnings = decode(raw)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_detect_delimiter(text), strict=True)

    header: list[str] | None = None
    rows: list[list[str | None]] = []
    empty_rows = 0
    try:
        for record in reader:
            if not record or all(not cell.strip() for cell in record) and header is None:
                continue
            if header is None:
                header = [cell.strip() for cell in record]
                _check_header(header, settings)
                continue
            if all(not cell.strip() for cell in record):
                empty_rows += 1
                continue
            if len(record) != len(header):
                raise _invalid(
                    f"Line {reader.line_num} has {len(record)} fields but the header has "
                    f"{len(header)}. Fix the row and upload again."
                )
            cleaned = []
            for cell in record:
                if len(cell) > MAX_CELL_CHARS:
                    raise _invalid(f"A cell on line {reader.line_num} is longer than {MAX_CELL_CHARS} characters.")
                cell = cell.strip()
                cleaned.append(None if cell in MISSING_TOKENS else cell)
            rows.append(cleaned)
            if len(rows) > settings.max_rows:
                raise _invalid(f"Too many rows. The limit is {settings.max_rows:,} data rows.")
    except csv.Error as exc:
        raise _invalid(f"Malformed CSV near line {reader.line_num}: {exc}.")

    if header is None:
        raise _invalid("No header row was found.")
    if not rows:
        raise _invalid("The file has a header row but no data rows.")

    if empty_rows:
        warnings.append(f"Skipped {empty_rows} completely empty row(s). Row numbers count only the remaining data rows.")

    data: dict[str, pd.Series] = {}
    columns: list[dict] = []
    for index, name in enumerate(header):
        values = [row[index] for row in rows]
        present = [v for v in values if v is not None]
        numbers = [_to_number(v) for v in present]
        parsed = sum(n is not None for n in numbers)
        missing = len(values) - len(present)

        if present and parsed == len(present):
            kind = "numeric"
            data[name] = pd.Series(
                [np.nan if v is None else float(v) for v in values], dtype="float64"
            )
        else:
            kind = "text" if present else "empty"
            data[name] = pd.Series(values, dtype="object")
            if present and any("," in v for v in present) and all(_DECIMAL_COMMA.match(v) for v in present):
                warnings.append(
                    f"Column '{name}' appears to use commas inside numbers (for example {present[0]!r}). "
                    "Decimal commas and thousands separators are not supported, so it was treated as text. "
                    "Export the file using a decimal point."
                )
            elif present and parsed / len(present) >= 0.5:
                bad = [v for v, n in zip(present, numbers) if n is None][:3]
                warnings.append(
                    f"Column '{name}' is mostly numeric but contains non-numeric values "
                    f"(e.g. {', '.join(repr(b) for b in bad)}). It was treated as text and excluded "
                    "from numeric statistics."
                )
        if kind == "empty":
            warnings.append(f"Column '{name}' has no values.")
        columns.append(
            {"name": name, "type": kind, "missing": missing, "unique": len(set(present))}
        )

    return ParsedCSV(pd.DataFrame(data, columns=header), columns, warnings)


def _check_header(header: list[str], settings: Settings) -> None:
    if len(header) > settings.max_columns:
        raise _invalid(f"Too many columns. The limit is {settings.max_columns}.")
    if any(not name for name in header):
        raise _invalid("Every column needs a name; the header contains a blank column name.")
    if any(len(name) > 120 for name in header):
        raise _invalid("Column names must be 120 characters or fewer.")
    duplicates = sorted({n for n in header if header.count(n) > 1})
    if duplicates:
        raise _invalid(f"Duplicate column names: {', '.join(duplicates)}.")
    if all(_to_number(n) is not None for n in header):
        raise _invalid("The first row looks like data. Add a header row naming each column.")


def to_records(frame: pd.DataFrame) -> list[dict]:
    """JSON-safe rows (NaN -> None)."""
    return [
        {k: (None if v is None or (isinstance(v, float) and math.isnan(v)) else v) for k, v in row.items()}
        for row in frame.to_dict(orient="records")
    ]
