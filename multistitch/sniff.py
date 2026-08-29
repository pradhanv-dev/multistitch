"""Auto-detect CSV file format: delimiter, encoding, BOM, line endings.

Power Query and Excel both sniff delimiters and encodings on import. multistitch
does the same so users can drop in CSVs from any source — Excel-India (`;`),
Excel-Windows (`\r\n` + cp1252), POSIX (`\n` + utf-8), etc.

Heuristics:
- BOM (UTF-8 `\xef\xbb\xbf`): stripped; encoding reported as `utf-8-sig`.
- Encoding: try utf-8, then cp1252 (Windows default), then latin-1 (fallback
  that always succeeds on bytes).
- Delimiter: csv.Sniffer with a fixed set (, ; \t |). Falls back to "," on
  ambiguous samples.
- Line endings: detect `\r\n` in the first 4 KB.

Limitations: csv.Sniffer is heuristic. Files with only one row or with quoted
delimiters in the first few hundred bytes may mis-detect. We expose
`--delimiter` in the CLI as an escape hatch.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


# Encodings we try, in order. Each must accept the same bytes without error.
_ENCODINGS = ("utf-8", "cp1252", "latin-1")

# Delimiters we'll auto-detect between. Excludes exotic ones (^ : ;) to avoid
# confusing Power Query's defaults; pipe is the only non-Excel one because it's
# common in logs.
_DELIMITERS = ",;\t|"


@dataclass(frozen=True)
class SniffInfo:
    """Detected format for a single CSV file.

    Attributes:
        delimiter: One of `,` `;` `\t` `|`.
        encoding: Text encoding to pass to `open()` / `csv.reader`.
        has_bom: True if the file starts with the UTF-8 BOM (\\xef\\xbb\\xbf).
                 The encoding will already strip it (`utf-8-sig`).
        line_ending: `\\r\\n` or `\\n`. (Used only for diagnostic reporting;
                     csv module handles either transparently.)
    """

    delimiter: str
    encoding: str
    has_bom: bool
    line_ending: str


def sniff(path: Path) -> SniffInfo:
    """Detect format of the CSV file at `path`. Reads up to 8 KB for sniffing."""
    raw = path.read_bytes()
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:] if has_bom else raw

    line_ending = "\r\n" if b"\r\n" in body[:4096] else "\n"

    encoding = _detect_encoding(body)

    # Use utf-8-sig if BOM is present: Python's utf-8-sig codec
    # automatically strips the BOM when reading the file.
    if has_bom and encoding == "utf-8":
        encoding = "utf-8-sig"

    # Delimiter detection operates on decoded text
    text = body.decode(encoding, errors="replace")
    sample = text[:8192]
    delimiter = _detect_delimiter(sample)

    return SniffInfo(
        delimiter=delimiter,
        encoding=encoding,
        has_bom=has_bom,
        line_ending=line_ending,
    )


def _detect_encoding(body: bytes) -> str:
    """Try utf-8 first, then cp1252, then latin-1.
    
    Note: This function is called on the body AFTER the BOM has been stripped
    by sniff(). The sniff() function handles converting to utf-8-sig.
    """
    for enc in _ENCODINGS:
        try:
            body.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    # latin-1 always succeeds; this line is defensive only.
    return "latin-1"


def _detect_delimiter(sample: str) -> str:
    """Use csv.Sniffer. Returns "," if it can't decide."""
    if not sample.strip():
        return ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=_DELIMITERS)
        if dialect.delimiter in _DELIMITERS:
            return dialect.delimiter
    except csv.Error:
        pass
    # Manual fallback: count occurrences in the first non-empty line.
    first_line = next((ln for ln in sample.splitlines() if ln.strip()), "")
    counts = {d: first_line.count(d) for d in _DELIMITERS}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","
