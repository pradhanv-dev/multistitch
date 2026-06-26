# csvmerge

> **Power-Query-quality CSV merging.** Stdlib-only Python CLI + zero-install browser demo.

[![CI](https://github.com/your-username/csvmerge/actions/workflows/test.yml/badge.svg)](https://github.com/your-username/csvmerge/actions/workflows/test.yml)
[![Pages](https://github.com/your-username/csvmerge/actions/workflows/pages.yml/badge.svg)](https://github.com/your-username/csvmerge/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Merge multiple CSV files into one — the way **Power Query's *Append Queries*** does — without Excel, without uploading your data anywhere, and without `pip install`.

![csvmerge demo](docs/screenshot.png)

## Features

| | |
|---|---|
| **🔒 100% private** | CLI runs locally. Browser demo runs in your browser. Files never leave your machine. |
| **📄 Source filename as first column** | Always. Configurable name (default `Source file`). |
| **🔍 Auto-detects delimiters** | `,` `;` `\t` `\|` — Excel-India's `;` "feature" handled automatically. |
| **🌐 Auto-detects encoding** | UTF-8, UTF-8 BOM, cp1252 (Excel-Windows), Latin-1 fallback. |
| **🧠 Fuzzy header reconciliation** | `Customer Name` ↔ `name` ↔ `customer_name` become **one** column. Token-Jaccard similarity, threshold-tunable. |
| **📐 Schema union** | Every column from every file is preserved. Missing cells stay blank — never dropped. |
| **⚠️ Per-row error isolation** | A row with the wrong field count goes to `errors.csv`; the rest of the merge keeps going. (Power Query "Keep Errors" semantics.) |
| **🇮🇳 Excel-friendly output** | UTF-8 with BOM + CRLF line endings. ₹, Devanagari, accents — all round-trip correctly. |
| **🐍 Stdlib-only Python CLI** | Zero runtime dependencies. Runs on Python 3.9+ anywhere. |
| **🌐 Zero-install browser demo** | Drag-drop, instant. Deploys to GitHub Pages from this repo. |

## Quick start

### Browser demo (no install)

👉 **[Try it now on GitHub Pages](#)** — drop two CSVs and see the merge live.

### Python CLI

```bash
# Clone the repo
git clone https://github.com/your-username/csvmerge.git
cd csvmerge

# Use it directly — no pip install needed (stdlib-only)
python -m csvmerge merge a.csv b.csv -o merged.csv

# Or install (optional)
pip install -e .
csvmerge merge a.csv b.csv -o merged.csv
```

### Multiple files via glob

```bash
# On macOS / Linux (shell expands the glob)
csvmerge merge "data/q1/*.csv" "data/q2/*.csv" -o all.csv

# Cross-platform (Python-side glob expansion)
csvmerge merge --glob "data/*.csv" -o all.csv
```

### Real-world flags

```bash
csvmerge merge --glob "orders/*.csv" \
               -o all_orders.csv \
               --source-col "Source file" \        # first column name
               --threshold 0.34 \                  # fuzzy match strictness
               --errors errors.csv                 # sidecar for bad rows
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

| | Power Query (Excel) | csvmerge |
|---|---|---|
| Append multiple files | ✅ | ✅ |
| Auto-detect delimiter | ✅ | ✅ (`,` `;` `\t` `\|`) |
| Auto-detect encoding | ✅ | ✅ (UTF-8, BOM, cp1252, Latin-1) |
| Fuzzy header reconciliation | manual M code | ✅ automatic, threshold-tunable |
| Source filename as first column | manual M step | ✅ automatic |
| Bad rows | fail or coerce | ✅ isolated to sidecar CSV |
| Cost | Excel licence | free, MIT |
| Runs in browser | ❌ (Power BI does) | ✅ |

## The algorithm in one paragraph

For each input file, **sniff** the delimiter / encoding / BOM / line ending.
For each file's headers, **normalize** to lowercase + underscore-delimited tokens.
**Reconcile** headers across all files using **token-Jaccard similarity** (default threshold 0.34):
the first file's header order is canonical; later files contribute columns that don't fuzzy-match
an existing canonical key. **Stream** each file's rows, building output rows as
`[source_filename, value_for_canonical_col_1, value_for_canonical_col_2, ...]`.
Missing columns produce empty cells (schema union). Rows with the wrong field count go
to `result.row_errors`, not `result.rows_written`. Write the output with UTF-8 BOM and CRLF so
Excel opens it cleanly.

## Development

```bash
git clone https://github.com/your-username/csvmerge.git
cd csvmerge
pip install -e ".[dev]"

# Run the test suite
pytest -q

# Run the browser demo locally
cd docs && python -m http.server 8765
# open http://localhost:8765/

# Run the end-to-end browser smoke test
python tests/_smoke_browser.py
```

## Project layout

```
csvmerge/
├── csvmerge/                   # Python package (stdlib-only)
│   ├── __init__.py
│   ├── __main__.py             # python -m csvmerge entry
│   ├── cli.py                  # argparse
│   ├── merger.py               # core merge()
│   ├── reconcile.py            # header normalization + token-Jaccard
│   ├── sniff.py                # delimiter / encoding / BOM detection
│   └── errors.py               # MergeError, RowError
├── tests/                      # pytest
│   ├── test_errors.py
│   ├── test_sniff.py
│   ├── test_reconcile.py
│   ├── test_merger.py
│   ├── test_cli.py
│   ├── _smoke_browser.py       # Playwright end-to-end
│   └── fixtures/               # Real CSV fixtures (customers_q1.csv etc.)
├── docs/                       # GitHub Pages site
│   ├── index.html
│   ├── app.js
│   ├── styles.css
│   ├── vendor/papaparse.min.js # locally bundled
│   ├── _config.yml             # Jekyll theme
│   └── screenshot.png
├── sample_data/                # demo artifacts for review
│   ├── orders_jan.csv          # 500 rows
│   ├── orders_feb.csv          # 420 rows, semicolon-delimited (Excel-India)
│   ├── orders_mar.csv          # 380 rows, UTF-8 BOM
│   ├── merged_orders.csv       # output of merging all 3 (1,300 rows)
│   ├── customers_q1.csv
│   ├── customers_q2.csv
│   └── merged_customers_demo.csv
├── .github/workflows/
│   ├── test.yml                # pytest on push (Python 3.9-3.12)
│   └── pages.yml               # Deploy docs/ to GitHub Pages
├── pyproject.toml
├── LICENSE                     # MIT
└── README.md
```

## License

MIT — see [LICENSE](LICENSE).

## Publishing to GitHub

1. Create a new repo on GitHub: <https://github.com/new>
   - Name: `csvmerge`
   - Public or private — your call.
   - **Do not** initialize with README, .gitignore, or license (you have them locally).
2. Push:
   ```bash
   cd csvmerge
   git remote add origin https://github.com/<your-username>/csvmerge.git
   git branch -M main
   git push -u origin main
   ```
3. **Enable Pages**: repo → Settings → Pages → Source: "GitHub Actions".
   The `pages.yml` workflow will deploy `docs/` automatically on the next push.
4. After ~1 minute, your demo is live at
   `https://<your-username>.github.io/csvmerge/`.

> The badges in this README use `your-username` as a placeholder — replace with your
> actual GitHub username to make them point at your repo.
