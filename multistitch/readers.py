"""File readers for multistitch.

Each reader returns the same shape:
    (headers: list[str], rows: list[list[str]])

This lets the merger treat CSV and XLSX inputs identically — same
fuzzy reconciliation, same schema union, same per-row error isolation.

CSV reading uses the sniffer output for delimiter/encoding. XLSX uses
openpyxl in read-only mode for memory efficiency.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import List, Tuple

from .sniff import SniffInfo, sniff


def read_csv(path: Path, info: SniffInfo) -> Tuple[List[str], List[List[str]]]:
    """Read a CSV file using pre-sniffed format info.

    Returns (headers, rows). The first non-empty line is treated as the header.
    """
    with path.open("r", encoding=info.encoding, newline="") as f:
        reader = csv.reader(f, delimiter=info.delimiter)
        rows = list(reader)
    if not rows:
        return [], []
    return list(rows[0]), rows[1:]


def read_xlsx(path: Path, sheet_index: int = 0) -> Tuple[List[str], List[List[str]]]:
    """Read the first sheet (by default) of an XLSX file.

    Cells are stringified:
    - None (empty cell) -> ''
    - datetime/date -> ISO format (YYYY-MM-DD)
    - int/float/bool -> str(value)
    - everything else -> str(value)

    Returns (headers, rows). The first row is treated as the header.
    """
    # Imported lazily so the package works even without openpyxl installed
    # (CSV-only mode). The CLI / merger triggers an ImportError with a
    # helpful message if XLSX is requested without the optional dep.
    from openpyxl import load_workbook

    # read_only=True + data_only=True: faster, ignore formulas, get computed values
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        sheets = wb.sheetnames
        if not sheets:
            return [], []
        ws = wb[sheets[sheet_index]]

        all_rows = []
        for row in ws.iter_rows(values_only=True):
            all_rows.append([_stringify_cell(v) for v in row])

        if not all_rows:
            return [], []
        return list(all_rows[0]), all_rows[1:]
    finally:
        wb.close()


def _stringify_cell(value) -> str:
    """Convert an XLSX cell value to a plain string for CSV output."""
    if value is None:
        return ""
    # datetime/date subclasses datetime, so check date first
    if hasattr(value, 'isoformat'):
        try:
            return value.isoformat()
        except (AttributeError, TypeError):
            return str(value)
    return str(value)


def read_any(path: Path) -> Tuple[List[str], List[List[str]]]:
    """Read a CSV or XLSX file based on its extension.

    Dispatches by extension. Returns (headers, rows).
    """
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return read_xlsx(path)
    # Default: treat as CSV (covers .csv, .tsv, .txt, no extension, etc.)
    info = sniff(path)
    return read_csv(path, info)