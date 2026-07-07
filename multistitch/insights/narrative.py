"""Render an InsightsReport as human-readable markdown.

Combines per-column stats + detected patterns into a single narrative
summary that a human can scan in 10 seconds.
"""

from __future__ import annotations

from typing import List, Sequence

from .stats import ColumnStats, ColumnType
from .patterns import Pattern, Severity


SEVERITY_PREFIX = {
    Severity.CRITICAL: "🔴",
    Severity.WARNING: "🟡",
    Severity.NOTICE: "🔵",
    Severity.INFO: "ℹ️",
}


def render_narrative(
    row_count: int,
    columns: Sequence[str],
    stats: dict,
    patterns: List[Pattern],
    file_errors: Sequence[str],
) -> str:
    """Produce a human-readable markdown summary of the merged data."""
    lines: List[str] = []

    # ---------- Header / TL;DR ----------
    n_cols = len(columns)
    n_data_cols = n_cols - 1 if columns and columns[0].lower().startswith("source") else n_cols

    lines.append(f"# MultiStitch Insights")
    lines.append("")
    lines.append(f"**{row_count:,} rows × {n_data_cols} columns** merged successfully.")
    if file_errors:
        lines.append("")
        lines.append(f"⚠️ **{len(file_errors)} file warning(s):**")
        for err in file_errors:
            lines.append(f"  - {err}")
    lines.append("")

    # ---------- Health check (top of report) ----------
    critical = [p for p in patterns if p.severity == Severity.CRITICAL]
    warning = [p for p in patterns if p.severity == Severity.WARNING]
    if critical or warning:
        lines.append("## Health Check")
        lines.append("")
        for p in critical + warning:
            lines.append(f"- {SEVERITY_PREFIX[p.severity]} **{p.title}** — {p.detail}")
        lines.append("")

    # ---------- Per-column summary (the meat) ----------
    lines.append("## Column Summary")
    lines.append("")
    lines.append("| Column | Type | Non-null | Notes |")
    lines.append("| --- | --- | --- | --- |")
    for col_name in columns:
        # Skip the source-file column in the per-column table
        if col_name.lower().startswith("source") and col_name.lower() in (
            "source file", "source_file", "sourcefile"
        ):
            continue
        if col_name not in stats:
            continue
        s = stats[col_name]
        notes = _notes_for_column(s)
        lines.append(f"| `{col_name}` | {s.type.value} | {s.count:,} | {notes} |")
    lines.append("")

    # ---------- Highlighted patterns (the "AI" part) ----------
    interesting = [p for p in patterns if p.severity in (Severity.INFO, Severity.NOTICE)]
    if interesting:
        lines.append("## What stands out")
        lines.append("")
        for p in interesting[:8]:  # cap to keep it scannable
            lines.append(f"- {SEVERITY_PREFIX[p.severity]} **{p.title}** — {p.detail}")
        if len(interesting) > 8:
            lines.append(f"- _...and {len(interesting) - 8} more observation(s)_")
        lines.append("")

    # ---------- Quick numeric snapshot ----------
    numeric_cols = [(n, s) for n, s in stats.items() if s.type == ColumnType.NUMERIC]
    if numeric_cols:
        lines.append("## Numeric ranges")
        lines.append("")
        for col_name, s in numeric_cols:
            if s.min is None or s.max is None:
                continue
            spread = s.max - s.min
            lines.append(
                f"- **{col_name}**: {s.min:,.2f} – {s.max:,.2f} "
                f"(mean {s.mean:,.2f}, median {s.median:,.2f}, spread {spread:,.2f})"
            )
        lines.append("")

    # ---------- Date range ----------
    date_cols = [(n, s) for n, s in stats.items() if s.type == ColumnType.DATE]
    if date_cols:
        lines.append("## Date ranges")
        lines.append("")
        for col_name, s in date_cols:
            if s.min_date and s.max_date:
                lines.append(
                    f"- **{col_name}**: {s.min_date} → {s.max_date} "
                    f"({s.date_range_days:,} day span)"
                )
        lines.append("")

    return "\n".join(lines)


def _notes_for_column(s: ColumnStats) -> str:
    """Generate a short notes string for the per-column summary table."""
    if s.type == ColumnType.NUMERIC:
        parts = []
        if s.min is not None and s.max is not None:
            parts.append(f"range {s.min:,.2f}–{s.max:,.2f}")
        if s.mean is not None:
            parts.append(f"avg {s.mean:,.2f}")
        if s.outliers:
            parts.append(f"⚠️ {len(s.outliers)} outlier(s)")
        return ", ".join(parts) if parts else "—"

    if s.type == ColumnType.DATE:
        if s.min_date and s.max_date:
            return f"{s.min_date} → {s.max_date} ({s.date_range_days:,}d)"
        return "—"

    if s.type == ColumnType.ID:
        if s.has_duplicates:
            return f"⚠️ {s.duplicate_count} duplicate(s)"
        return f"unique: {s.unique:,}"

    # STRING
    total = s.count + s.null_count
    null_pct = (s.null_count / total * 100) if total else 0
    parts = [f"{s.unique:,} unique"]
    if s.null_count:
        parts.append(f"{null_pct:.0f}% empty")
    if s.top_values:
        top = s.top_values[0]
        parts.append(f"top: {top[0]!r} ({top[1]})")
    return ", ".join(parts) if parts else "—"