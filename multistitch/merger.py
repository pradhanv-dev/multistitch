"""Core merge() function for multistitch.

Combines the readers, sniffer, and reconciler into the user-facing API.
Supports both CSV and XLSX inputs transparently — dispatch by file extension.

Pipeline:
  1. For each input path: detect format (CSV vs XLSX), read header + all rows.
  2. Reconcile all headers into a canonical column order (first file's order wins).
  3. Stream each file's rows, writing `[source_filename, ...reconciled values]`
     to the output CSV with UTF-8 BOM (Excel-friendly).
  4. Per-row error isolation: rows with the wrong field count go to
     `result.row_errors`; the file keeps streaming.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Tuple, Union

from .errors import RowError
from .readers import read_any, read_csv, read_xlsx
from .reconcile import reconcile_headers
from .sniff import sniff


# Public default for the source-filename column.
DEFAULT_SOURCE_COL = "Source file"

# File extensions handled as XLSX. Anything else is treated as CSV.
_XLSX_SUFFIXES = (".xlsx", ".xlsm")


@dataclass
class MergeResult:
    """Result of a merge operation.

    Attributes:
        rows_written: Total data rows successfully written to the output.
        row_errors: Per-row errors (wrong field count, etc.). Each carries
                    the source path, 1-indexed line number, and raw data.
        file_errors: File-level warnings (missing path, empty file, no header,
                     openpyxl not installed for XLSX, etc.). Empty on success.
        columns: List of canonical column names (source column first, then
                 reconciled canonical names in first-file order). Populated
                 after merge() completes; useful for downstream analysis.
        rows: List of [source_file, *values] rows that were written to the output.
              Populated after merge() completes; for downstream analysis.
    """

    rows_written: int = 0
    row_errors: List[RowError] = field(default_factory=list)
    file_errors: List[str] = field(default_factory=list)
    columns: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)


def _is_xlsx(path: Path) -> bool:
    return path.suffix.lower() in _XLSX_SUFFIXES


def _read_input(path: Path) -> Tuple[List[str], List[List[str]]]:
    """Read an input file based on its extension. Returns (headers, rows).

    Dispatches to read_xlsx for .xlsx/.xlsm, read_csv (with sniffer) otherwise.
    Raises OSError, UnicodeDecodeError, or ImportError (openpyxl missing)
    which the caller catches.
    """
    if _is_xlsx(path):
        return read_xlsx(path)
    info = sniff(path)
    return read_csv(path, info)


def merge(
    inputs: Iterable[Union[str, Path]],
    output: Union[str, Path],
    *,
    source_col: str = DEFAULT_SOURCE_COL,
    threshold: float = 0.34,
    progress_callback=None,
) -> MergeResult:
    """Merge multiple CSV/XLSX files into one.

    Args:
        inputs: Iterable of file paths (strings or pathlib.Path).
                Each path's extension determines the reader (.xlsx/.xlsm -> XLSX,
                anything else -> CSV).
        output: Path for the merged output CSV.
        source_col: Column name for the source-filename column.
                    Defaults to "Source file" — appears as the FIRST column.
        threshold: Token-Jaccard threshold for fuzzy header reconciliation.
                   See multistitch.reconcile for details.
        progress_callback: Optional callable(rows_written: int) invoked
                           periodically during the stream and once at the
                           end. Useful for CLI progress indicators.

    Returns:
        MergeResult with row counts and any errors encountered. Bad rows are
        isolated (do not stop the merge) and surfaced in `row_errors`.
    """
    output = Path(output)
    result = MergeResult()
    _callback = progress_callback
    _next_progress_at = 1000 if _callback else None

    # --- Phase 1: read each input fully into memory ---
    file_data: List[Tuple[Path, List[str], List[List[str]]]] = []  # (path, headers, rows)
    for raw_path in inputs:
        path = Path(raw_path)
        if not path.exists():
            result.file_errors.append(f"{path}: file not found")
            continue
        if path.stat().st_size == 0:
            result.file_errors.append(f"{path}: file is empty")
            continue

        try:
            headers, rows = _read_input(path)
        except ImportError as e:
            # openpyxl not installed when XLSX requested
            result.file_errors.append(
                f"{path}: openpyxl is required for XLSX files. "
                f"Install with: pip install 'multistitch[xlsx]' ({e})"
            )
            continue
        except (OSError, UnicodeDecodeError) as e:
            result.file_errors.append(f"{path}: read error ({e})")
            continue

        if not headers and not rows:
            result.file_errors.append(f"{path}: no header row")
            continue

        file_data.append((path, headers, rows))

    # --- Phase 2: reconcile headers to canonical column order ---
    if file_data:
        canonical_order, groups = reconcile_headers(
            [h for _, h, _ in file_data], threshold=threshold
        )
    else:
        canonical_order, groups = [], {}

    columns = [source_col] + canonical_order

    # Build reverse map: original_header -> canonical_key (for fast lookup).
    # This is the bridge between each file's local header naming and the
    # canonical column order — and what makes fuzzy reconciliation work.
    orig_to_canonical: dict = {}
    for canonical, originals in groups.items():
        for orig in originals:
            orig_to_canonical[orig] = canonical

    # --- Phase 3: write rows to output ---
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as out_f:
        writer = csv.writer(out_f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(columns)

        for path, headers, rows in file_data:
            col_index: dict = {h: i for i, h in enumerate(headers)}

            for row_number, row in enumerate(rows, start=2):
                if len(row) != len(headers):
                    result.row_errors.append(RowError(
                        message=(
                            f"expected {len(headers)} fields, "
                            f"got {len(row)}"
                        ),
                        source=str(path),
                        row_number=row_number,
                        data=list(row),
                    ))
                    continue

                # Build output row: [filename, *values_for_canonical_cols]
                out_row = [path.name]
                for canonical in canonical_order:
                    value = ""
                    for orig_header, idx in col_index.items():
                        if orig_to_canonical.get(orig_header) == canonical:
                            value = row[idx]
                            break
                    out_row.append(value)
                writer.writerow(out_row)
                result.rows_written += 1
                result.rows.append(out_row)
                if _callback is not None and result.rows_written >= _next_progress_at:
                    _callback(result.rows_written)
                    _next_progress_at = result.rows_written + 1000

    # Expose the canonical column order for downstream consumers (insights, etc.)
    result.columns = list(columns)

    if _callback is not None:
        _callback(result.rows_written)  # final call so callers see the total

    return result