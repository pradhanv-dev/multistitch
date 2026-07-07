"""Per-column descriptive statistics for a merged dataset.

Takes the merge result (columns + rows of strings) and returns structured
per-column stats. Type detection is heuristic-based:
  - ID:  column is mostly unique, values match a common ID pattern (alphanumeric+dashes)
  - DATE: column parses as ISO 8601 date for >=80% of non-null values
  - NUMERIC: column parses as a number (after stripping currency symbols) for >=80% of non-null values
  - STRING: everything else (catches mixed types, free text, categories)
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import List, Optional, Sequence


class ColumnType(str, Enum):
    """Type classification for a column."""
    NUMERIC = "numeric"
    STRING = "string"
    DATE = "date"
    ID = "id"


# Matches things like "ORD-1001", "CUST-0042", "SKU-12345-AB"
_ID_PATTERN = re.compile(r"^[A-Za-z]+[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*$")
# Strip common currency symbols and thousands separators for numeric parsing
_CURRENCY_CHARS = str.maketrans("", "", "\u20b9$€£¥₹,")
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%Y-%m-%dT%H:%M:%S",
]


@dataclass
class ColumnStats:
    """Descriptive stats for a single column."""
    name: str
    type: ColumnType
    count: int               # non-null values
    null_count: int          # empty / whitespace-only values
    unique: int = 0

    # Numeric
    min: Optional[float] = None
    max: Optional[float] = None
    mean: Optional[float] = None
    median: Optional[float] = None
    outliers: List[float] = field(default_factory=list)

    # Date
    min_date: Optional[date] = None
    max_date: Optional[date] = None
    date_range_days: Optional[int] = None

    # String / ID
    top_values: List[tuple] = field(default_factory=list)  # [(value, count), ...] top 5
    has_duplicates: bool = False
    duplicate_count: int = 0

    def to_dict(self) -> dict:
        """Serialize for JSON output. Drops None values for clean output."""
        d = {"name": self.name, "type": self.type.value}
        for k, v in self.__dict__.items():
            if k in ("name", "type"):
                continue
            if v is None or v == [] or v == 0 or v is False:
                # Keep explicit zeros / False for clarity in some contexts, but
                # for JSON we want compact output: drop empties
                if v == 0 and k in ("null_count", "duplicate_count"):
                    pass  # keep 0s — they're meaningful
                elif v is None or v == [] or v is False:
                    continue
            d[k] = v
        return d


# ---------- helpers ----------


def _is_null(value: str) -> bool:
    if value is None:
        return True
    s = str(value).strip()
    return s == "" or s.lower() in ("null", "none", "n/a", "nan")


def _try_parse_number(s: str) -> Optional[float]:
    """Try to parse as a number, stripping currency symbols and commas."""
    cleaned = s.translate(_CURRENCY_CHARS).strip()
    if not cleaned:
        return None
    # Try int first, then float
    try:
        return int(cleaned)
    except ValueError:
        pass
    try:
        return float(cleaned)
    except ValueError:
        return None


def _try_parse_date(s: str) -> Optional[date]:
    """Try to parse as a date. Returns None on failure."""
    cleaned = s.strip()
    if not cleaned:
        return None
    # ISO format shortcut
    try:
        return date.fromisoformat(cleaned[:10])
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _looks_like_id(values: Sequence[str]) -> bool:
    """Heuristic: ID column has high uniqueness and matches an ID-like pattern."""
    if len(values) < 3:
        return False
    unique = set(values)
    # >80% unique, AND at least 80% match an ID pattern
    if len(unique) / len(values) < 0.8:
        return False
    pattern_matches = sum(1 for v in values if _ID_PATTERN.match(v))
    return pattern_matches / len(values) >= 0.8


# ---------- main entry point ----------


def compute_column_stats(
    columns: Sequence[str],
    rows: Sequence[Sequence[str]],
) -> dict:
    """Compute per-column stats. Returns dict[column_name, ColumnStats]."""
    result: dict = {}

    for col_idx, col_name in enumerate(columns):
        col_values = [row[col_idx] if col_idx < len(row) else "" for row in rows]
        stats = _stats_for_column(col_name, col_values)
        result[col_name] = stats

    return result


def _stats_for_column(name: str, values: Sequence[str]) -> ColumnStats:
    """Compute stats for a single column."""
    non_null = [v for v in values if not _is_null(v)]
    null_count = len(values) - len(non_null)

    stats = ColumnStats(name=name, type=ColumnType.STRING, count=len(non_null), null_count=null_count)

    if not non_null:
        return stats

    # Type detection (in priority order: ID > DATE > NUMERIC > STRING)
    n = len(non_null)

    # Try dates first
    dates = []
    for v in non_null:
        d = _try_parse_date(v)
        if d is not None:
            dates.append(d)
    date_ratio = len(dates) / n
    if date_ratio >= 0.8:
        stats.type = ColumnType.DATE
        stats.min_date = min(dates)
        stats.max_date = max(dates)
        stats.date_range_days = (stats.max_date - stats.min_date).days
        return stats

    # Try numbers
    numbers = []
    for v in non_null:
        n_val = _try_parse_number(v)
        if n_val is not None:
            numbers.append(n_val)
    num_ratio = len(numbers) / n
    if num_ratio >= 0.8:
        stats.type = ColumnType.NUMERIC
        stats.min = min(numbers)
        stats.max = max(numbers)
        stats.mean = statistics.mean(numbers)
        stats.median = statistics.median(numbers)
        # Outliers via IQR method, with fallback to absolute deviation when
        # IQR is 0 (data is heavily clustered with rare extremes).
        sorted_nums = sorted(numbers)
        if len(sorted_nums) >= 4:
            quartiles = statistics.quantiles(sorted_nums, n=4)
            q1, q3 = quartiles[0], quartiles[2]
        else:
            q1, q3 = sorted_nums[0], sorted_nums[-1]
        iqr = q3 - q1
        if iqr > 0:
            lower = q1 - 1.5 * iqr
            upper = q3 + 1.5 * iqr
            stats.outliers = [n for n in numbers if n < lower or n > upper]
        else:
            # IQR=0: most values are at q1=q3. Treat anything more than 3x the
            # median (and at least 100 units away) as an outlier.
            # Useful for "10 rows of 100 + 5 rows of 10000" patterns.
            if stats.median != 0:
                threshold = max(abs(stats.median) * 3, 100)
                stats.outliers = [
                    n for n in numbers
                    if abs(n - stats.median) > threshold
                ]
        return stats

    # Check if it's an ID column (high uniqueness + ID pattern)
    if _looks_like_id(non_null):
        stats.type = ColumnType.ID
        stats.unique = len(set(non_null))
        stats.has_duplicates = stats.unique < len(non_null)
        stats.duplicate_count = len(non_null) - stats.unique
        return stats

    # String / categorical
    stats.type = ColumnType.STRING
    counts: dict = {}
    for v in non_null:
        counts[v] = counts.get(v, 0) + 1
    stats.unique = len(counts)
    # Top 5 by count
    sorted_counts = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    stats.top_values = sorted_counts[:5]
    return stats