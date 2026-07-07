"""Tests for multistitch.insights.stats.

Per-column descriptive statistics computed from a merged dataset.
The merger already returns rows (list of lists) + columns; this module
turns that into structured per-column stats.
"""

from datetime import date

from multistitch.insights.stats import ColumnStats, compute_column_stats
from multistitch.insights import ColumnType


def _build(columns, rows):
    return columns, rows


# ---------- numeric columns ----------


def test_numeric_column_basic_stats():
    columns, rows = _build(
        ["amount"],
        [["100"], ["200"], ["300"], ["400"], ["500"]],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["amount"].type == ColumnType.NUMERIC
    assert stats["amount"].count == 5
    assert stats["amount"].null_count == 0
    assert stats["amount"].min == 100
    assert stats["amount"].max == 500
    assert stats["amount"].mean == 300.0
    assert stats["amount"].median == 300.0


def test_numeric_column_handles_currency_strings():
    columns, rows = _build(
        ["amount"],
        [["\u20b91,500"], ["\u20b92,200"], ["\u20b9800"]],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["amount"].type == ColumnType.NUMERIC
    assert stats["amount"].min == 800
    assert stats["amount"].max == 2200
    assert stats["amount"].count == 3


def test_numeric_column_with_nulls():
    columns, rows = _build(
        ["amount"],
        [["100"], [""], ["300"], [""], ["500"]],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["amount"].null_count == 2
    assert stats["amount"].count == 3
    assert stats["amount"].mean == 300.0  # mean of 100, 300, 500


def test_numeric_column_outliers_iqr_method():
    """Values > Q3 + 1.5*IQR or < Q1 - 1.5*IQR are flagged as outliers."""
    columns, rows = _build(
        ["amount"],
        [[str(x)] for x in [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 1000]],
    )
    stats = compute_column_stats(columns, rows)
    # 1000 is far above Q3 (~17.5) — should be flagged
    assert 1000 in stats["amount"].outliers


# ---------- string columns ----------


def test_string_column_basic_stats():
    columns, rows = _build(
        ["city"],
        [["Mumbai"], ["Delhi"], ["Mumbai"], ["Pune"], ["Mumbai"], [""]],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["city"].type == ColumnType.STRING
    assert stats["city"].count == 5
    assert stats["city"].null_count == 1
    assert stats["city"].unique == 3  # Mumbai, Delhi, Pune
    # top values should be Mumbai (3) and Delhi (1) / Pune (1)
    top_dict = dict(stats["city"].top_values)
    assert top_dict["Mumbai"] == 3


def test_string_column_with_id_pattern():
    """Columns that look like IDs (e.g. 'ORD-1001', 'CUST-0042') are flagged as ID type."""
    columns, rows = _build(
        ["order_id"],
        [[f"ORD-{i:04d}"] for i in range(1, 11)],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["order_id"].type == ColumnType.ID


def test_id_column_unique_count_equals_total():
    """ID columns should be unique — flag if they aren't."""
    # 10 unique values out of 10 (100% unique, well above 80% threshold)
    columns, rows = _build(
        ["order_id"],
        [[f"ORD-{i:04d}"] for i in range(1, 11)],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["order_id"].type == ColumnType.ID
    assert stats["order_id"].unique == 10
    assert stats["order_id"].has_duplicates is False


def test_id_column_with_duplicates_falls_back_to_string():
    """If an 'ID-looking' column has too many duplicates (< 80% unique),
    it's not really an ID — fall back to string classification."""
    columns, rows = _build(
        ["order_id"],
        [["ORD-1"], ["ORD-2"], ["ORD-3"], ["ORD-1"], ["ORD-2"], ["ORD-3"]] * 4,  # 50% unique
    )
    stats = compute_column_stats(columns, rows)
    assert stats["order_id"].type == ColumnType.STRING


# ---------- date columns ----------


def test_date_column_detected_from_iso_format():
    columns, rows = _build(
        ["order_date"],
        [
            ["2026-01-15"],
            ["2026-02-20"],
            ["2026-03-10"],
            ["2026-04-05"],
        ],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["order_date"].type == ColumnType.DATE
    assert stats["order_date"].min_date == date(2026, 1, 15)
    assert stats["order_date"].max_date == date(2026, 4, 5)
    assert stats["order_date"].date_range_days == 80


def test_date_column_with_mixed_formats_typed_as_string():
    """If a column has inconsistent date formats, type falls back to string."""
    columns, rows = _build(
        ["date"],
        [["2026-01-15"], ["15/02/2026"], ["March 3, 2026"]],
    )
    stats = compute_column_stats(columns, rows)
    assert stats["date"].type == ColumnType.STRING  # couldn't parse all


# ---------- empty / all-null columns ----------


def test_all_null_column_typed_as_string():
    columns, rows = _build(["x"], [[""], [""], [""]])
    stats = compute_column_stats(columns, rows)
    assert stats["x"].type == ColumnType.STRING
    assert stats["x"].null_count == 3
    assert stats["x"].count == 0


def test_empty_rows_handled():
    columns, rows = _build(["x", "y"], [])
    stats = compute_column_stats(columns, rows)
    assert stats["x"].count == 0
    assert stats["y"].count == 0


# ---------- mixed types in one column ----------


def test_mixed_string_and_number_typed_as_string():
    """A column with 50/50 mix gets typed as string (can't decide)."""
    columns, rows = _build(
        ["mixed"],
        [["100"], ["200"], ["hello"], ["300"], ["world"]],
    )
    stats = compute_column_stats(columns, rows)
    # Should be string since not predominantly numeric
    assert stats["mixed"].type == ColumnType.STRING


# ---------- insights structure ----------


def test_returns_dict_of_column_stats():
    columns, rows = _build(["a", "b"], [["1", "x"], ["2", "y"]])
    stats = compute_column_stats(columns, rows)
    assert isinstance(stats, dict)
    assert set(stats.keys()) == {"a", "b"}
    assert all(isinstance(s, ColumnStats) for s in stats.values())