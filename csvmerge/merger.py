"""Core merge() function for csvmerge.

Combines the sniffer, reconciler, and csv module into the user-facing API.

Pipeline:
  1. For each input path: sniff format, read header row, store for streaming.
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
from typing import Iterable, List, Union

from .errors import RowError
from .reconcile import reconcile_headers
from .sniff import sniff


# Public default for the source-filename column.
DEFAULT_SOURCE_COL = "Source file"


@dataclass
class MergeResult:
    """Result of a merge operation.

    Attributes:
        rows_written: Total data rows successfully written to the output.
        row_errors: Per-row errors (wrong field count, etc.). Each carries
                    the source path, 1-indexed line number, and raw data.
        file_errors: File-level warnings (missing path, empty file, no header).
                     Empty on success.
    """

    rows_written: int = 0
    row_errors: List[RowError] = field(default_factory=list)
    file_errors: List[str] = field(default_factory=list)


def merge(
    inputs: Iterable[Union[str, Path]],
    output: Union[str, Path],
    *,
    source_col: str = DEFAULT_SOURCE_COL,
    threshold: float = 0.34,
) -> MergeResult:
    """Merge multiple CSV files into one.

    Args:
        inputs: Iterable of file paths (strings or pathlib.Path).
        output: Path for the merged output CSV.
        source_col: Column name for the source-filename column.
                    Defaults to "Source file" — appears as the FIRST column.
        threshold: Token-Jaccard threshold for fuzzy header reconciliation.
                   See csvmerge.reconcile for details.

    Returns:
        MergeResult with row counts and any errors encountered. Bad rows are
        isolated (do not stop the merge) and surfaced in `row_errors`.
    """
    output = Path(output)
    result = MergeResult()

    # --- Phase 1: collect and sniff each input ---
    file_info: List[tuple] = []  # (path, info, headers)
    for raw_path in inputs:
        path = Path(raw_path)
        if not path.exists():
            result.file_errors.append(f"{path}: file not found")
            continue
        if path.stat().st_size == 0:
            result.file_errors.append(f"{path}: file is empty")
            continue

        info = sniff(path)
        try:
            with path.open("r", encoding=info.encoding, newline="") as f:
                reader = csv.reader(f, delimiter=info.delimiter)
                try:
                    headers = next(reader)
                except StopIteration:
                    result.file_errors.append(f"{path}: no header row")
                    continue
        except (OSError, UnicodeDecodeError) as e:
            result.file_errors.append(f"{path}: read error ({e})")
            continue

        file_info.append((path, info, headers))

    # --- Phase 2: reconcile headers to canonical column order ---
    # We keep the groups dict so we can map original headers to canonical keys
    # when streaming rows.
    if file_info:
        canonical_order, groups = reconcile_headers(
            [h for _, _, h in file_info], threshold=threshold
        )
    else:
        canonical_order, groups = [], {}

    columns = [source_col] + canonical_order

    # Build reverse map: original_header -> canonical_key (for fast lookup).
    # This is the bridge between each file's local header naming and the
    # canonical column order.
    orig_to_canonical: dict = {}
    for canonical, originals in groups.items():
        for orig in originals:
            orig_to_canonical[orig] = canonical

    # --- Phase 3: stream rows to output ---
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as out_f:
        writer = csv.writer(out_f, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(columns)

        for path, info, headers in file_info:
            # Map original header -> column index in source file
            col_index: dict = {h: i for i, h in enumerate(headers)}

            try:
                with path.open("r", encoding=info.encoding, newline="") as src:
                    reader = csv.reader(src, delimiter=info.delimiter)
                    next(reader)  # skip header
                    for row_number, row in enumerate(reader, start=2):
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
                                # Use the precomputed reverse map; this is what
                                # makes fuzzy reconciliation actually work —
                                # 'name' (q2) correctly maps to 'customer_name'.
                                if orig_to_canonical.get(orig_header) == canonical:
                                    value = row[idx]
                                    break
                            out_row.append(value)
                        writer.writerow(out_row)
                        result.rows_written += 1
            except (OSError, UnicodeDecodeError) as e:
                result.file_errors.append(f"{path}: read error during streaming ({e})")

    return result
