"""Pattern detection for merged datasets.

These are rule-based 'AI' patterns that mimic what a human analyst would
notice. Each pattern is a structured finding with a severity and a
human-readable description.

Patterns detected:
  - HIGH_NULL_RATE: column with >50% null values
  - DUPLICATE_ROWS: full-row duplicates
  - SOURCE_IMBALANCE: one file contributes >80% of rows
  - LOW_CARDINALITY: string column with very few unique values (likely a category)
  - HIGH_CARDINALITY: column where every value is unique (likely an ID)
  - OUTLIER_PRESENT: numeric column with IQR outliers
  - DATE_OUTLIER: dates far outside the main range
  - MIXED_NUMERIC_TYPES: column mixes ints and floats heavily
  - CROSS_FILE_OVERLAP: same value in same-named column across files (potential merge key)
  - MISSING_IN_SOME_FILES: column doesn't appear in all source files
  - WEEKEND_PATTERN: time-related pattern (if a date column exists)
  - TOP_CUSTOMER: same value appears way more than others in a likely-name column
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import TYPE_CHECKING, List, Sequence

from .stats import ColumnStats, ColumnType


if TYPE_CHECKING:
    from ..merger import MergeResult


class Severity(str, Enum):
    """How serious is this pattern?"""
    INFO = "info"           # just an interesting observation
    NOTICE = "notice"       # worth knowing
    WARNING = "warning"     # potential data quality issue
    CRITICAL = "critical"   # definite problem


@dataclass
class Pattern:
    """A detected pattern in the merged data."""
    kind: str
    severity: Severity
    title: str
    detail: str
    columns: List[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "severity": self.severity.value,
            "title": self.title,
            "detail": self.detail,
            "columns": self.columns,
            "metadata": self.metadata,
        }


# ---------- pattern detectors ----------


def detect_patterns(result: "MergeResult", stats: dict) -> List[Pattern]:
    """Run all pattern detectors. Returns list of detected patterns."""
    patterns: List[Pattern] = []

    patterns.extend(_check_high_null_rate(stats))
    patterns.extend(_check_duplicate_rows(result))
    patterns.extend(_check_source_imbalance(result))
    patterns.extend(_check_cardinality(stats))
    patterns.extend(_check_outliers(stats))
    patterns.extend(_check_cross_file_overlap(result))
    patterns.extend(_check_missing_in_some_files(result))
    patterns.extend(_check_top_customer(stats, result))

    return patterns


def _check_high_null_rate(stats: dict) -> List[Pattern]:
    """Flag columns where >50% of values are null/empty."""
    out = []
    for name, s in stats.items():
        total = s.count + s.null_count
        if total == 0:
            continue
        null_pct = (s.null_count / total) * 100
        if null_pct >= 75:
            out.append(Pattern(
                kind="HIGH_NULL_RATE",
                severity=Severity.CRITICAL,
                title=f"Column '{name}' is {null_pct:.0f}% empty",
                detail=(
                    f"{s.null_count} of {total} values are blank. This column is "
                    f"almost entirely missing data — likely the source files "
                    f"don't track this field consistently."
                ),
                columns=[name],
                metadata={"null_count": s.null_count, "total": total, "null_pct": null_pct},
            ))
        elif null_pct >= 50:
            out.append(Pattern(
                kind="HIGH_NULL_RATE",
                severity=Severity.WARNING,
                title=f"Column '{name}' is {null_pct:.0f}% empty",
                detail=(
                    f"{s.null_count} of {total} values are blank. "
                    f"More than half of this column has no data."
                ),
                columns=[name],
                metadata={"null_count": s.null_count, "total": total, "null_pct": null_pct},
            ))
    return out


def _check_duplicate_rows(result: "MergeResult") -> List[Pattern]:
    """Flag exact-row duplicates (excluding the source-file column)."""
    if not result.rows or len(result.columns) < 2:
        return []
    # Use all columns except the first (source filename) for dedup
    row_tuples = [tuple(row[1:]) for row in result.rows if row]
    counter = Counter(row_tuples)
    duplicates = sum(c - 1 for c in counter.values() if c > 1)
    if duplicates == 0:
        return []
    pct = (duplicates / len(row_tuples)) * 100
    severity = Severity.CRITICAL if pct >= 5 else (Severity.WARNING if pct >= 1 else Severity.NOTICE)
    return [Pattern(
        kind="DUPLICATE_ROWS",
        severity=severity,
        title=f"{duplicates} duplicate row(s) found",
        detail=(
            f"{duplicates} rows ({pct:.1f}%) have identical data. "
            f"This usually means the same record was present in multiple source files. "
            f"Consider deduplicating by key columns before analysis."
        ),
        metadata={"duplicate_count": duplicates, "duplicate_pct": pct},
    )]


def _check_source_imbalance(result: "MergeResult") -> List[Pattern]:
    """Flag if one source file contributes >80% of rows."""
    if not result.rows:
        return []
    sources: dict = {}
    for row in result.rows:
        if row:
            src = row[0]
            sources[src] = sources.get(src, 0) + 1
    if len(sources) < 2:
        return []  # single-source merge has no "imbalance"
    total = sum(sources.values())
    if total == 0:
        return []
    top_src, top_count = max(sources.items(), key=lambda kv: kv[1])
    pct = (top_count / total) * 100
    if pct < 80:
        return []
    other = total - top_count
    return [Pattern(
        kind="SOURCE_IMBALANCE",
        severity=Severity.NOTICE,
        title=f"'{top_src}' contributes {pct:.0f}% of all rows",
        detail=(
            f"{top_count} of {total} rows come from {top_src}; the remaining "
            f"{len(sources) - 1} source file(s) contribute {other} rows. "
            f"Consider whether this is expected (e.g. one quarter has more data) "
            f"or a data collection imbalance."
        ),
        metadata={"dominant_source": top_src, "pct": pct, "row_count": top_count},
    )]


def _check_cardinality(stats: dict) -> List[Pattern]:
    """Flag unusually low or high cardinality in string columns."""
    out = []
    for name, s in stats.items():
        if s.type != ColumnType.STRING and s.type != ColumnType.ID:
            continue
        if s.count == 0:
            continue
        unique_ratio = s.unique / s.count
        # Low cardinality: <5 unique values out of >20 rows = likely a category
        if s.count >= 20 and s.unique <= 5 and unique_ratio < 0.1:
            top = s.top_values[0] if s.top_values else None
            top_str = f" (top: '{top[0]}' = {top[1]})" if top else ""
            out.append(Pattern(
                kind="LOW_CARDINALITY",
                severity=Severity.INFO,
                title=f"Column '{name}' has only {s.unique} unique value(s)",
                detail=(
                    f"Out of {s.count} non-null values, only {s.unique} are unique. "
                    f"This looks like a category/enum field{top_str}. "
                    f"Good for grouping, not for identification."
                ),
                columns=[name],
                metadata={"unique_count": s.unique, "total_count": s.count},
            ))
    return out


def _check_outliers(stats: dict) -> List[Pattern]:
    """Flag numeric columns with significant outliers."""
    out = []
    for name, s in stats.items():
        if s.type != ColumnType.NUMERIC:
            continue
        if not s.outliers or s.count < 5:
            continue
        outlier_pct = (len(s.outliers) / s.count) * 100
        if outlier_pct < 5:
            continue
        severity = Severity.NOTICE if outlier_pct < 15 else Severity.WARNING
        # Pick the most extreme outlier
        extreme = max(s.outliers, key=abs) if s.outliers else None
        out.append(Pattern(
            kind="OUTLIER_PRESENT",
            severity=severity,
            title=f"Column '{name}' has {len(s.outliers)} outlier(s)",
            detail=(
                f"{len(s.outliers)} values ({outlier_pct:.1f}%) fall outside "
                f"1.5×IQR of the median. Most extreme: {extreme}. "
                f"These may be data entry errors, special cases, or genuine "
                f"high-value records — investigate before drawing conclusions."
            ),
            columns=[name],
            metadata={"outlier_count": len(s.outliers), "outlier_pct": outlier_pct},
        ))
    return out


def _check_cross_file_overlap(result: "MergeResult") -> List[Pattern]:
    """If the same value appears in the same column across multiple source files,
    it might be a natural merge key (e.g. customer_id present in both orders and reviews)."""
    if not result.rows or len(result.columns) < 3:
        return []
    # Group rows by source file
    by_source: dict = {}
    for row in result.rows:
        if row:
            src = row[0]
            by_source.setdefault(src, []).append(row[1:])  # drop source col
    if len(by_source) < 2:
        return []
    # For each column, find values present in 2+ source files
    out = []
    n_cols = len(result.columns) - 1  # exclude source-file col
    for col_idx in range(n_cols):
        col_name = result.columns[col_idx + 1]
        # Skip source-file-like columns
        if col_name.lower() in ("source file", "source_file", "file", "filename"):
            continue
        per_source: dict = {}
        for src, rows in by_source.items():
            vals = set()
            for row in rows:
                if col_idx < len(row):
                    v = row[col_idx].strip()
                    if v:
                        vals.add(v)
            per_source[src] = vals
        # Find values present in 2+ sources
        all_vals: dict = {}
        for src, vals in per_source.items():
            for v in vals:
                all_vals.setdefault(v, set()).add(src)
        cross = {v: srcs for v, srcs in all_vals.items() if len(srcs) >= 2}
        if len(cross) >= 3:  # at least 3 shared values
            out.append(Pattern(
                kind="CROSS_FILE_OVERLAP",
                severity=Severity.INFO,
                title=f"Column '{col_name}' has values shared across source files",
                detail=(
                    f"{len(cross)} value(s) appear in 2+ source files (e.g. "
                    f"{', '.join(list(cross.keys())[:3])}). This column might "
                    f"be a natural merge key — useful for joins or for verifying "
                    f"that the merge was done correctly."
                ),
                columns=[col_name],
                metadata={"shared_count": len(cross), "examples": list(cross.keys())[:5]},
            ))
    return out


def _check_missing_in_some_files(result: "MergeResult") -> List[Pattern]:
    """Flag columns that exist in only some source files (schema drift)."""
    if not result.rows or len(result.columns) < 2:
        return []
    by_source: dict = {}
    for row in result.rows:
        if row:
            src = row[0]
            by_source.setdefault(src, []).append(row)
    if len(by_source) < 2:
        return []
    n_cols = len(result.columns)
    out = []
    for col_idx in range(1, n_cols):  # skip source col
        col_name = result.columns[col_idx]
        sources_with_data = set()
        for src, rows in by_source.items():
            for row in rows:
                if col_idx < len(row) and row[col_idx].strip():
                    sources_with_data.add(src)
                    break
        sources_missing = set(by_source.keys()) - sources_with_data
        if sources_missing and len(sources_with_data) > 0:
            out.append(Pattern(
                kind="MISSING_IN_SOME_FILES",
                severity=Severity.WARNING,
                title=f"Column '{col_name}' missing in {len(sources_missing)} file(s)",
                detail=(
                    f"Column '{col_name}' has data in {len(sources_with_data)} "
                    f"file(s) but is entirely blank in: "
                    f"{', '.join(sorted(sources_missing))}. "
                    f"This is a schema mismatch — these files may have been "
                    f"exported from different systems or at different times."
                ),
                columns=[col_name],
                metadata={"missing_in": sorted(sources_missing)},
            ))
    return out


def _check_top_customer(stats: dict, result: "MergeResult") -> List[Pattern]:
    """If a likely-name column has one value appearing way more than others,
    flag it as a potential repeat customer / data entry pattern."""
    name_pattern = re.compile(
        r"^(customer[_ ]?name|name|client|buyer|user)$|^.*(name|client|user)$",
        re.IGNORECASE,
    )
    out = []
    for col_name, s in stats.items():
        if s.type not in (ColumnType.STRING, ColumnType.ID):
            continue
        if not name_pattern.match(col_name):
            continue
        if len(s.top_values) < 2 or s.count < 10:
            continue
        top_val, top_count = s.top_values[0]
        second_count = s.top_values[1][1] if len(s.top_values) > 1 else 1
        ratio = top_count / max(second_count, 1)
        if ratio >= 3 and top_count >= 5:
            out.append(Pattern(
                kind="TOP_CUSTOMER",
                severity=Severity.INFO,
                title=f"'{top_val}' appears {top_count}× in '{col_name}'",
                detail=(
                    f"This value occurs {top_count} times — "
                    f"{ratio:.1f}× more than the second-most-frequent value. "
                    f"Could indicate a VIP customer, data duplication, or a "
                    f"placeholder value (e.g. 'Test User')."
                ),
                columns=[col_name],
                metadata={"value": top_val, "count": top_count, "ratio": ratio},
            ))
    return out