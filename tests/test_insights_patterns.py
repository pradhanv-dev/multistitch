"""Tests for multistitch.insights.patterns."""

from multistitch.insights.patterns import (
    Severity,
    detect_patterns,
)
from multistitch.insights.stats import compute_column_stats


def _make_result(columns, rows, file_errors=None):
    """Fake a MergeResult-like object for testing. Returns a SimpleNamespace."""
    from types import SimpleNamespace
    return SimpleNamespace(
        columns=columns,
        rows=rows,
        rows_written=len(rows),
        file_errors=file_errors or [],
    )


def _stats_and_patterns(columns, rows):
    """Run stats + pattern detection and return both. Helper for compact tests."""
    result = _make_result(columns, rows)
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(result, stats)
    return stats, patterns


# ---------- HIGH_NULL_RATE ----------


def test_high_null_rate_critical():
    """7 nulls out of 8 total = 88% null rate. Should be CRITICAL."""
    result = _make_result(["x"], [["1"], [""], [""], [""], [""], [""], [""], [""]])
    columns, rows = result.columns, result.rows
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(result, stats)
    null_patterns = [p for p in patterns if p.kind == "HIGH_NULL_RATE"]
    assert len(null_patterns) == 1
    assert null_patterns[0].severity == Severity.CRITICAL
    assert "88%" in null_patterns[0].title


def test_high_null_rate_warning_at_50_pct():
    result = _make_result(["x"], [[""], [""], [""], ["1"], ["1"], ["1"]])
    columns, rows = result.columns, result.rows
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(result, stats)
    null_patterns = [p for p in patterns if p.kind == "HIGH_NULL_RATE"]
    assert len(null_patterns) == 1
    assert null_patterns[0].severity == Severity.WARNING


def test_no_null_pattern_below_50_pct():
    result = _make_result(["x"], [[""], ["1"], ["2"], ["3"], ["4"], ["5"]])
    columns, rows = result.columns, result.rows
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(result, stats)
    null_patterns = [p for p in patterns if p.kind == "HIGH_NULL_RATE"]
    assert null_patterns == []


# ---------- DUPLICATE_ROWS ----------


def test_duplicate_rows_detected():
    columns = ["Source file", "name", "amount"]
    rows = [
        ["a.csv", "Alice", "100"],
        ["a.csv", "Bob", "200"],
        ["b.csv", "Alice", "100"],  # duplicate of row 0
        ["b.csv", "Cara", "300"],
    ]
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    dup = [p for p in patterns if p.kind == "DUPLICATE_ROWS"]
    assert len(dup) == 1
    assert dup[0].metadata["duplicate_count"] == 1


def test_no_duplicates_when_all_unique():
    columns = ["Source file", "id"]
    rows = [[f"f{i}.csv", str(i)] for i in range(10)]
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    assert not [p for p in patterns if p.kind == "DUPLICATE_ROWS"]


# ---------- SOURCE_IMBALANCE ----------


def test_source_imbalance_detected():
    columns = ["Source file", "x"]
    # 95 rows from a, 5 from b
    rows = [["a.csv", str(i)] for i in range(95)] + [["b.csv", str(i)] for i in range(5)]
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    imb = [p for p in patterns if p.kind == "SOURCE_IMBALANCE"]
    assert len(imb) == 1
    assert "a.csv" in imb[0].title


def test_no_imbalance_single_source():
    columns = ["Source file", "x"]
    rows = [["a.csv", str(i)] for i in range(10)]
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    assert not [p for p in patterns if p.kind == "SOURCE_IMBALANCE"]


# ---------- LOW_CARDINALITY ----------


def test_low_cardinality_detected():
    # 100 rows, only 3 unique values for "status"
    columns = ["status"]
    rows = [["paid"]] * 60 + [["pending"]] * 30 + [["failed"]] * 10
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    lc = [p for p in patterns if p.kind == "LOW_CARDINALITY"]
    assert len(lc) == 1
    assert lc[0].metadata["unique_count"] == 3


# ---------- OUTLIER_PRESENT ----------


def test_outlier_detected_in_numeric_column():
    columns = ["amount"]
    rows = [[str(x)] for x in [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 1000]]
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    out = [p for p in patterns if p.kind == "OUTLIER_PRESENT"]
    assert len(out) == 1
    assert out[0].metadata["outlier_count"] >= 1


# ---------- CROSS_FILE_OVERLAP ----------


def test_cross_file_overlap_detected():
    # customer_id "C001" appears in both a.csv and b.csv
    columns = ["Source file", "customer_id", "amount"]
    rows = (
        [["a.csv", f"C{i:03d}", str(100 + i)] for i in range(1, 11)]
        + [["b.csv", f"C{i:03d}", str(200 + i)] for i in range(5, 15)]
    )
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    overlap = [p for p in patterns if p.kind == "CROSS_FILE_OVERLAP"]
    # C005-C010 appear in both
    assert len(overlap) >= 1


# ---------- MISSING_IN_SOME_FILES ----------


def test_missing_in_some_files_detected():
    # "discount" only has data in a.csv, not b.csv
    columns = ["Source file", "name", "discount"]
    rows = (
        [["a.csv", "Alice", "0.10"],
         ["a.csv", "Bob", "0.05"],
         ["b.csv", "Cara", ""],
         ["b.csv", "Dan", ""]]
    )
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    missing = [p for p in patterns if p.kind == "MISSING_IN_SOME_FILES"]
    assert len(missing) == 1
    assert "b.csv" in missing[0].metadata["missing_in"]


# ---------- TOP_CUSTOMER ----------


def test_top_customer_detected():
    columns = ["customer_name"]
    rows = [["Alice"]] * 30 + [["Bob"]] * 8 + [["Cara"]] * 5
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    top = [p for p in patterns if p.kind == "TOP_CUSTOMER"]
    assert len(top) == 1
    assert top[0].metadata["value"] == "Alice"
    assert top[0].metadata["count"] == 30


def test_no_top_customer_if_distribution_is_even():
    columns = ["customer_name"]
    rows = [[f"Customer{i}"] for i in range(20)]
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    assert not [p for p in patterns if p.kind == "TOP_CUSTOMER"]


# ---------- end-to-end: multiple patterns in one merge ----------


def test_multiple_patterns_in_one_merge():
    columns = ["Source file", "customer_name", "amount", "status", "discount"]
    rows = (
        [["a.csv", "Alice", "100", "paid", "0.10"]] * 50
        + [["a.csv", "Bob", "200", "paid", "0.05"]] * 5
        + [["b.csv", "Alice", "100", "paid", ""]] * 30
        + [["b.csv", "Cara", "5000", "refunded", ""]] * 10  # outlier
    )
    # a.csv has 55 rows, b.csv has 40 — imbalance not 80%+
    # discount is 100% in a, 0% in b — MISSING_IN_SOME_FILES
    # 5000 is an outlier
    # Alice appears 80 times → TOP_CUSTOMER
    stats = compute_column_stats(columns, rows)
    patterns = detect_patterns(_make_result(columns, rows), stats)
    kinds = {p.kind for p in patterns}
    assert "MISSING_IN_SOME_FILES" in kinds
    assert "OUTLIER_PRESENT" in kinds
    assert "TOP_CUSTOMER" in kinds