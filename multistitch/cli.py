"""Command-line interface for multistitch.

Usage:
    python -m multistitch merge file1.csv file2.csv -o merged.csv
    python -m multistitch merge --glob "data/*.csv" -o merged.csv
    python -m multistitch merge a.csv b.csv -o out.csv --source-col "Source file" \\
                                                       --threshold 0.8 \\
                                                       --errors errors.csv

Exit codes:
    0 — success (file warnings OK if --no-fatal-warnings is the default)
    1 — fatal error (bad arguments, IO error, etc.)
    2 — argparse error (missing required args, unknown flag)
"""

from __future__ import annotations

import argparse
import csv
import sys
from glob import glob
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .merger import DEFAULT_SOURCE_COL, merge


def _build_parser() -> argparse.ArgumentParser:
    """Build the top-level argparse parser."""
    p = argparse.ArgumentParser(
        prog="multistitch",
        description=(
            "Power-Query-quality CSV merging. Stdlib-only. "
            "Auto-detects delimiter, encoding, BOM. "
            "Fuzzy-reconciles column headers across files."
        ),
    )
    p.add_argument(
        "--version", action="version", version=f"multistitch {__version__}",
    )

    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    # --- merge subcommand ---
    m = sub.add_parser(
        "merge",
        help="Merge multiple CSVs into one",
        description=(
            "Merge CSV files into a single output CSV. The source filename is "
            "always added as the FIRST column. Headers are fuzzy-reconciled "
            "across files (e.g. 'Customer Name' and 'name' become one column). "
            "Per-row errors are isolated to an optional --errors CSV."
        ),
    )
    # Two ways to provide inputs: positional paths, or --glob.
    inp = m.add_argument_group("inputs (provide one of these)")
    inp.add_argument(
        "inputs", nargs="*", help="Input CSV file paths (one or more).",
    )
    inp.add_argument(
        "--glob", dest="glob_pattern", metavar="PATTERN",
        help="Glob pattern for input CSVs (e.g. 'data/*.csv'). Cross-platform.",
    )
    m.add_argument(
        "-o", "--output", required=True,
        help="Path for the merged output CSV.",
    )
    m.add_argument(
        "--source-col", default=DEFAULT_SOURCE_COL, metavar="NAME",
        help=f"Column name for the source-filename column (default: {DEFAULT_SOURCE_COL!r}).",
    )
    m.add_argument(
        "--threshold", type=float, default=0.34, metavar="FLOAT",
        help=(
            "Token-Jaccard threshold for fuzzy header reconciliation (0..1). "
            "Higher = stricter (fewer merges). Default 0.34."
        ),
    )
    m.add_argument(
        "--errors", metavar="PATH",
        help="If set, write per-row errors to this CSV file.",
    )
    m.add_argument(
        "--quiet", "-q", action="store_true",
        help="Suppress the summary line on stderr.",
    )
    m.add_argument(
        "--insights", metavar="PATH", default=None,
        help=(
            "If set, write the AI insights report to this Markdown file. "
            "The same report is always printed to stderr unless --no-insights is set."
        ),
    )
    m.add_argument(
        "--no-insights", action="store_true",
        help="Skip printing the insights report to stderr (still applies --insights if set).",
    )
    return p


def _resolve_inputs(args: argparse.Namespace) -> List[Path]:
    """Resolve the input file list from positional args and/or --glob."""
    paths: List[Path] = []
    if args.glob_pattern:
        paths.extend(Path(p) for p in sorted(glob(args.glob_pattern)))
    if args.inputs:
        paths.extend(Path(p) for p in args.inputs)
    return paths


def _write_row_errors(errors_path: Path, row_errors) -> None:
    """Write the row-error report as a CSV."""
    with errors_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "row_number", "message", "data"])
        for err in row_errors:
            w.writerow([err.source, err.row_number, err.message, err.data])


def _cmd_merge(args: argparse.Namespace) -> int:
    """Execute the merge subcommand. Returns the process exit code."""
    inputs = _resolve_inputs(args)
    if not inputs:
        print("multistitch merge: no input files (provide paths or --glob)", file=sys.stderr)
        return 2

    output = Path(args.output)

    # Progress callback: show an in-place counter on stderr if it's a TTY.
    # For non-TTY (piped output, CI logs), suppress — keeps logs clean.
    _show_progress = (
        not args.quiet
        and sys.stderr.isatty()
        and not args.errors  # avoid clobbering row-error file path messages
    )
    _last_shown_rows = [0]

    def _on_progress(rows_written: int) -> None:
        if not _show_progress:
            return
        # Use backslash-r in the write below to overwrite the same line in-place.
        sys.stderr.write(f"\r  ... merged {rows_written:,} rows   ")
        sys.stderr.flush()
        _last_shown_rows[0] = rows_written

    try:
        result = merge(
            inputs, output,
            source_col=args.source_col,
            threshold=args.threshold,
            progress_callback=_on_progress if _show_progress else None,
        )
    except (OSError, ValueError) as e:
        print(f"multistitch: {e}", file=sys.stderr)
        return 1

    # Finish the progress line cleanly (newline) before any subsequent output
    if _show_progress and _last_shown_rows[0] > 0:
        sys.stderr.write("\n")
        sys.stderr.flush()

    # Sidecar error file
    if args.errors and result.row_errors:
        _write_row_errors(Path(args.errors), result.row_errors)

    # File-level warnings (always informational, never fatal)
    for msg in result.file_errors:
        print(f"WARN: {msg}", file=sys.stderr)

    # Summary
    if not args.quiet:
        n_inputs = len(inputs)
        summary = (
            f"Merged {result.rows_written} rows from {n_inputs} input(s); "
            f"{len(result.row_errors)} row error(s); "
            f"{len(result.file_errors)} file warning(s)."
        )
        print(summary, file=sys.stderr)

    # AI insights: analyze the merged data and surface patterns/anomalies
    try:
        from .insights import analyze
        report = analyze(result)
        if not args.no_insights and not args.quiet:
            print("\n" + report.narrative, file=sys.stderr)
        if args.insights:
            Path(args.insights).write_text(report.narrative, encoding="utf-8")
            print(f"Insights report written to {args.insights}", file=sys.stderr)
    except Exception as e:
        # Insights are a "nice to have" — never block the merge itself
        print(f"WARN: insights analysis failed: {e}", file=sys.stderr)

    return 0


_SUBCOMMANDS = {
    "merge": _cmd_merge,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point. Returns the process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    handler = _SUBCOMMANDS.get(args.cmd)
    if handler is None:  # argparse should prevent this; defensive.
        parser.print_help()
        return 2
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
