"""Tests for the top-level insights.analyze() function and narrative rendering."""

from multistitch.insights import analyze
from multistitch.merger import MergeResult


def _make_result(columns, rows, file_errors=None):
    r = MergeResult()
    r.columns = columns
    r.rows = rows
    r.rows_written = len(rows)
    r.file_errors = file_errors or []
    return r


def test_analyze_returns_insights_report():
    result = _make_result(
        ["Source file", "name", "amount"],
        [
            ["a.csv", "Alice", "100"],
            ["a.csv", "Bob", "200"],
            ["b.csv", "Cara", "300"],
        ],
    )
    report = analyze(result)
    assert report.row_count == 3
    assert report.column_count == 3
    assert "Source file" in report.columns
    assert "name" in report.stats
    assert isinstance(report.narrative, str)
    assert len(report.narrative) > 50  # non-trivial output


def test_analyze_narrative_contains_tldr():
    result = _make_result(
        ["Source file", "x"],
        [["a.csv", "1"], ["b.csv", "2"], ["a.csv", "3"]],
    )
    report = analyze(result)
    # TL;DR should mention row + column count
    assert "3 rows" in report.narrative
    assert "column" in report.narrative.lower()


def test_analyze_source_breakdown():
    result = _make_result(
        ["Source file", "x"],
        [["a.csv", "1"], ["a.csv", "2"], ["b.csv", "3"]],
    )
    report = analyze(result)
    assert report.source_breakdown == {"a.csv": 2, "b.csv": 1}


def test_analyze_to_dict_is_json_serializable():
    import json
    result = _make_result(
        ["Source file", "name", "amount"],
        [["a.csv", "Alice", "100"], ["b.csv", "Bob", "200"]],
    )
    report = analyze(result)
    d = report.to_dict()
    # Should be JSON-serializable without errors
    json.dumps(d)


def test_narrative_mentions_patterns():
    result = _make_result(
        ["Source file", "amount"],
        [["a.csv", str(x)] for x in [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 1000]],
    )
    report = analyze(result)
    # Outlier pattern should be in the narrative
    assert "outlier" in report.narrative.lower() or "1000" in report.narrative


def test_narrative_shows_file_warnings():
    result = _make_result(
        ["Source file", "x"],
        [["a.csv", "1"]],
        file_errors=["missing.csv: file not found", "bad.csv: read error"],
    )
    report = analyze(result)
    assert "missing.csv" in report.narrative
    assert "bad.csv" in report.narrative


def test_narrative_includes_numeric_ranges():
    result = _make_result(
        ["Source file", "amount"],
        [
            ["a.csv", "100"], ["a.csv", "200"], ["a.csv", "300"],
            ["a.csv", "400"], ["a.csv", "500"],
        ],
    )
    report = analyze(result)
    assert "100" in report.narrative
    assert "500" in report.narrative
    assert "300" in report.narrative  # mean


def test_narrative_handles_empty_data():
    """Empty merge should not crash narrative generation."""
    result = _make_result(["Source file", "x"], [])
    report = analyze(result)
    assert "0 rows" in report.narrative
    assert isinstance(report.narrative, str)


def test_narrative_handles_only_source_col():
    """Edge case: merge with only the source-file column (no data)."""
    result = _make_result(["Source file"], [["a.csv"], ["b.csv"]])
    report = analyze(result)
    assert "2 rows" in report.narrative