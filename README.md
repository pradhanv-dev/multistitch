# csvmerge

> Power-Query-quality CSV merging. Stdlib-only Python CLI + zero-install browser demo.

Merge multiple CSV files into one, the way Power Query's *Append Queries* would — without Excel.

- **Source filename as first column** (always, configurable name)
- **Auto-detects `,` `;` `\t` `|`** delimiters — works with Excel-India exports
- **Fuzzy column reconciliation** — `Customer Name`, `name`, `customer_name` collapse into one column
- **Schema union** — every column from every file is preserved (missing cells are blank, not dropped)
- **Per-row error isolation** — a corrupt row goes to `_errors.csv`; valid rows still merge
- **UTF-8 with BOM output** — opens cleanly in Excel with ₹, Devanagari, accents intact
- **Stdlib-only Python CLI** — runs anywhere Python 3.9+ exists, no `pip install` required
- **Privacy-first browser demo** — drag-drop, fully client-side, no upload

## Install

```bash
pip install csvmerge
```

Or skip the install and run from source (zero deps):

```bash
git clone https://github.com/<you>/csvmerge.git
cd csvmerge
python -m csvmerge merge a.csv b.csv -o out.csv
```

## Usage

```bash
csvmerge merge input1.csv input2.csv input3.csv -o merged.csv

# Globs work via shell expansion (or the --glob flag on Windows cmd):
csvmerge merge "data/q1/*.csv" "data/q2/*.csv" -o all.csv

# Customise the source-filename column name and fuzzy-match threshold:
csvmerge merge *.csv -o out.csv --source-col "Source file" --threshold 0.8

# Save row errors to a sidecar file:
csvmerge merge *.csv -o out.csv --errors errors.csv
```

## How it compares to Power Query

| | Power Query (Excel) | csvmerge |
|---|---|---|
| Append multiple files | ✓ | ✓ |
| Auto-detect delimiter | ✓ | ✓ |
| Fuzzy header reconciliation | manual / M code | automatic, threshold-tunable |
| Source filename column | manual M step | automatic, first column |
| Bad rows | fail or coerce | isolated to errors.csv |
| Cost | Excel licence | free, MIT |
| Runs in browser | ✗ (Power BI does) | ✓ (GitHub Pages demo) |

## Try in browser

Open the GitHub Pages demo link (configured in your fork) → drag in two CSVs → see the merge live.

## Development

```bash
git clone https://github.com/<you>/csvmerge.git
cd csvmerge
pip install -e ".[dev]"
pytest -q
```

## License

MIT
