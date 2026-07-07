"""Tests for multistitch.errors."""

from multistitch.errors import MergeError, RowError


def test_merge_error_carries_source_path():
    """MergeError should remember which input file caused the problem."""
    err = MergeError("bad header", source="a.csv")
    assert err.source == "a.csv"
    assert "bad header" in str(err)


def test_row_error_carries_row_number_and_data():
    """RowError should remember which row in which file failed, and the row's content."""
    err = RowError("too few fields", source="a.csv", row_number=42, data=["x"])
    assert err.row_number == 42
    assert err.data == ["x"]
    assert err.source == "a.csv"
    assert "too few fields" in str(err)


def test_merge_error_source_optional():
    """A MergeError without a source should still work (for pre-file errors)."""
    err = MergeError("config invalid")
    assert err.source is None
    assert "config invalid" in str(err)
