# MultiStitch

> **Power-Query-quality CSV + XLSX merging.** Stdlib-only Python CLI + zero-install browser demo.

[![CI](https://github.com/pradhanv-dev/csv-merger/actions/workflows/test.yml/badge.svg)](https://github.com/pradhanv-dev/csv-merger/actions/workflows/test.yml)
[![Pages](https://github.com/pradhanv-dev/csv-merger/actions/workflows/pages.yml/badge.svg)](https://github.com/pradhanv-dev/csv-merger/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

Merge multiple CSV and XLSX files into one — the way **Power Query's *Append Queries*** does — without Excel, without uploading your data anywhere, and without `pip install`.

![MultiStitch demo](docs/screenshot.png)

## Features

| | |
|---|---|
| **🔒 100% private** | CLI runs locally. Browser demo runs in your browser. Files never leave your machine. |
| **📄 Source filename as first column** | Always. Configurable name (default `Source file`). |
| **📊 CSV + XLSX inputs** | Mix `.csv`, `.tsv`, `.txt`, `.xlsx`, `.xlsm` freely. Fuzzy reconciliation works across formats. |
| **🔍 Auto-detects delimiters** | `,` `;` `\t` `\|` — Excel-India's `;` "feature" handled automatically. |
| **🌐 Auto-detects encoding** | UTF-8, UTF-8 BOM, cp1252 (Excel-Windows), Latin-1 fallback. |
| **🧠 Fuzzy header reconciliation** | `Customer Name` ↔ `name` ↔ `customer_name` become **one** column. Token-Jaccard similarity, threshold-tunable. |
| **📐 Schema union** | Every column from every file is preserved. Missing cells stay blank — never dropped. |
| **⚠️ Per-row error isolation** | A row with the wrong field count goes to `errors.csv`; the rest of the merge keeps going. (Power Query "Keep Errors" semantics.) |
| **🇮🇳 Excel-friendly output** | UTF-8 with BOM + CRLF line endings. ₹, Devanagari, accents — all round-trip correctly. |
| **🐍 Stdlib-only Python CLI** | Zero runtime dependencies for CSV. XLSX needs `pip install multistitch[xlsx]` (one extra package). |
| **🌐 Zero-install browser demo** | Drag-drop, instant. Deploys to GitHub Pages from this repo. |

## Quick start

### Browser demo (no install)

👉 **[Try it now on GitHub Pages](https://pradhanv-dev.github.io/csv-merger/)** — drop two CSVs or XLSX files and see the merge live.

### Python CLI

```bash
# CSV-only (stdlib, no install needed)
python -m multistitch merge a.csv b.csv -o merged.csv

# With XLSX support (one extra package)
pip install -e ".[xlsx]"
python -m multistitch merge jan.xlsx feb.csv mar.csv -o all.csv
```

### Multiple files via glob

```bash
# On macOS / Linux (shell expands the glob)
python -m multistitch merge "data/q1/*.csv" "data/q2/*.csv" -o all.csv

# Cross-platform (Python-side glob expansion; picks up .csv, .xlsx, .xlsm)
python -m multistitch merge --glob "data/*" -o all.csv
```

### Format mixing — CSV and XLSX together

Just drop them in. MultiStitch dispatches by file extension:

```bash
python -m multistitch merge jan-orders.xlsx feb-orders.csv mar-orders.xlsx -o all.csv
```

Fuzzy reconciliation works across formats — `Customer Name` in an XLSX column will match `name` in a CSV column. Numbers, dates, and empty cells in XLSX are stringified consistently (numbers via `str()`, dates via `isoformat()`).

> **XLSX specifics**: only the first sheet of each workbook is read (matches Excel's default behavior). Short rows in XLSX are padded with empty cells (Excel's behavior, not an error). Strict per-row field count applies to CSV inputs.

### All CLI flags

```bash
python -m multistitch merge [options] file1.csv [file2.xlsx ...]
```

| Flag | Default | Meaning |
|---|---|---|
| `-o, --output` | (required) | Output CSV path |
| `--source-col` | `"Source file"` | Name for the filename column (always first) |
| `--threshold` | `0.34` | Token-Jaccard cutoff. Lower = more aggressive fuzzy merging. |
| `--errors` | (none) | If set, write per-row errors to this path. |
| `--glob` | (none) | Glob pattern for inputs (alternative to positional paths). |
| `--quiet, -q` | off | Suppress the summary line on stderr. |

## How it compares to Power Query

| | Power Query (Excel) | MultiStitch |
|---|---|---|
| Append multiple files | ✅ | ✅ |
| Auto-detect delimiter | ✅ | ✅ (`,` `;` `\t` `\|`) |
| Auto-detect encoding | ✅ | ✅ (UTF-8, BOM, cp1252, Latin-1) |
| CSV + XLSX mixed inputs | ✅ | ✅ |
| Fuzzy header reconciliation | manual M code | ✅ automatic, threshold-tunable |
| Source filename as first column | manual M step | ✅ automatic |
| Bad rows | fail or coerce | ✅ isolated to sidecar CSV |
| Cost | Excel licence | free, MIT |
| Runs in browser | ❌ (Power BI does) | ✅ |

## The algorithm in one paragraph

For each input file, **sniff** the delimiter / encoding / BOM / line ending (CSV only — XLSX uses SheetJS in the browser, openpyxl on the CLI).
For each file's headers, **normalize** to lowercase + underscore-delimited tokens.
**Reconcile** headers across all files using **token-Jaccard similarity** (default threshold 0.34):
the first file's header order is canonical; later files contribute columns that don't fuzzy-match an existing canonical key.
**Stream** each file's rows, building output rows as `[source_filename, value_for_canonical_col_1, value_for_canonical_col_2, ...]`.
Missing columns produce empty cells (schema union). Rows with the wrong field count go to `result.row_errors`, not `result.rows_written`. Write the output with UTF-8 BOM and CRLF so Excel opens it cleanly.

## Project layout

```
MultiStitch/
├── multistitch/                # Python package (CSV: stdlib-only; XLSX: needs openpyxl)
│   ├── __init__.py
│   ├── __main__.py             # python -m multistitch entry
│   ├── cli.py                  # argparse
│   ├── merger.py               # core merge() — dispatches CSV vs XLSX by extension
│   ├── readers.py              # CSV reader (via sniffer) + XLSX reader (openpyxl)
│   ├── reconcile.py            # header normalization + token-Jaccard
│   ├── sniff.py                # delimiter / encoding / BOM detection
│   └── errors.py               # MergeError, RowError
├── tests/                      # pytest (67 tests across 6 modules)
│   ├── test_errors.py          (3 tests)
│   ├── test_sniff.py           (9 tests)
│   ├── test_reconcile.py       (17 tests)
│   ├── test_merger.py          (17 tests)
│   ├── test_cli.py             (10 tests)
│   ├── test_xlsx.py            (11 tests)
│   ├── _smoke_browser.py       # Playwright end-to-end (CSV)
│   ├── _smoke_xlsx.py          # Playwright end-to-end (XLSX)
│   └── fixtures/               # Real CSV fixtures
├── docs/                       # GitHub Pages site
│   ├── index.html
│   ├── app.js                  # CSV (PapaParse) + XLSX (SheetJS) readers
│   ├── styles.css
│   ├── vendor/papaparse.min.js # locally bundled
│   ├── vendor/xlsx.full.min.js # locally bundled
│   ├── _config.yml             # Jekyll theme
│   └── screenshot.png
├── sample_data/                # demo artifacts for review
│   ├── orders_q1.xlsx          # 800 rows, 9 cols
│   ├── orders_q2.xlsx          # 750 rows, 11 cols (fuzzy headers)
│   ├── orders_q3.xlsx          # 900 rows, 13 cols
│   ├── customers.xlsx          # 500 rows, 7 cols
│   ├── inventory.xlsx          # 204 rows + 2nd sheet (ignored)
│   ├── orders_small.xlsx       # 50 rows for visual checks
│   ├── orders_jan.csv          # 500 rows
│   ├── orders_feb.csv          # 420 rows, semicolon-delimited
│   ├── orders_mar.csv          # 380 rows, UTF-8 BOM
│   ├── orders_jan.xlsx         # same data as orders_jan.csv (for format-mix testing)
│   ├── customers_q1.csv
│   ├── customers_q2.csv
│   └── merged_*.csv            # example outputs
├── .github/workflows/
│   ├── test.yml                # pytest on push (Python 3.9-3.12)
│   └── pages.yml               # Deploy docs/ to GitHub Pages
├── pyproject.toml
├── LICENSE                     # MIT
└── README.md
```

## Development

```bash
git clone https://github.com/pradhanv-dev/csv-merger.git
cd csv-merger
pip install -e ".[dev]"

# Run the test suite (67 tests)
pytest -q

# Run the browser demo locally
cd docs && python -m http.server 8765
# open http://localhost:8765/

# Run the end-to-end browser smoke tests
python tests/_smoke_browser.py    # CSV
python tests/_smoke_xlsx.py       # XLSX
```

## License

MIT — see [LICENSE](LICENSE).