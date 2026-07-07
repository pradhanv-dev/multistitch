"""Public API for the insights module.

Usage:
    from multistitch.insights import analyze
    report = analyze(merge_result)
    print(report.narrative)        # human-readable markdown
    print(report.stats.to_dict())    # structured per-column data
    print(report.patterns)           # list of detected patterns
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, List

from .stats import ColumnStats, ColumnType, compute_column_stats
from .patterns import Pattern, detect_patterns
from .narrative import render_narrative


if TYPE_CHECKING:
    from ..merger import MergeResult


@dataclass
class InsightsReport:
    """Combined insights for a merge result."""
    row_count: int
    column_count: int
    columns: List[str]
    source_breakdown: dict          # {filename: row_count}
    stats: dict                     # {column_name: ColumnStats}
    patterns: List[Pattern]
    narrative: str                  # human-readable markdown

    def to_dict(self) -> dict:
        return {
            "row_count": self.row_count,
            "column_count": self.column_count,
            "columns": self.columns,
            "source_breakdown": self.source_breakdown,
            "stats": {name: s.to_dict() for name, s in self.stats.items()},
            "patterns": [p.to_dict() for p in self.patterns],
            "narrative": self.narrative,
        }


def analyze(result: "MergeResult") -> InsightsReport:
    """Compute all insights for a merge result.

    Args:
        result: The MergeResult returned by multistitch.merge().

    Returns:
        InsightsReport with stats, patterns, and a narrative summary.
    """
    # Per-column stats
    stats = compute_column_stats(result.columns, result.rows)

    # Pattern detection
    patterns = detect_patterns(result, stats)

    # Narrative (human-readable markdown)
    narrative = render_narrative(
        row_count=result.rows_written,
        columns=result.columns,
        stats=stats,
        patterns=patterns,
        file_errors=result.file_errors,
    )

    # Source breakdown (count rows per source file)
    source_breakdown: dict = {}
    for row in result.rows:
        if row:  # skip empty rows
            src = row[0]
            source_breakdown[src] = source_breakdown.get(src, 0) + 1

    return InsightsReport(
        row_count=result.rows_written,
        column_count=len(result.columns),
        columns=list(result.columns),
        source_breakdown=source_breakdown,
        stats=stats,
        patterns=patterns,
        narrative=narrative,
    )


__all__ = ["analyze", "InsightsReport", "ColumnStats", "ColumnType", "Pattern"]