"""Tests for multistitch.merger — the main merge() function.

These tests use real CSV fixtures copied from the existing mergemint project
(sample_data/customers_q1.csv, sample_data/customers_q2.csv) so the merger is
exercised against realistic schema-overlap data.
"""

from pathlib import Path

from multistitch import MergeResult, merge


FIX = Path(__file__).parent / "fixtures"


# ---------- filename-as-first-column (the headline requirement) ----------


def test_filename_is_first_column(tmp_path):
    """The very first column of the merged output must be the source filename."""
    a = FIX / "customers_q1.csv"
    out = tmp_path / "out.csv"
    merge([a], out)
    text = out.read_text(encoding="utf-8-sig")
    first_line = text.splitlines()[0]
    # Default source column name is "Source file" (per spec).
    assert first_line.startswith("Source file,"), f"got: {first_line!r}"


def test_filename_value_uses_basename_not_full_path(tmp_path):
    """Row[0] should be just the filename, not the full path (cleaner output)."""
    a = FIX / "customers_q1.csv"
    out = tmp_path / "out.csv"
    merge([a], out)
    lines = out.read_text(encoding="utf-8-sig").splitlines()
    # First data line: source filename then Alice's data
    assert lines[1].startswith("customers_q1.csv,"), f"got: {lines[1]!r}"


# ---------- core Power-Query-style behavior ----------


def test_merges_overlapping_schemas_with_fuzzy_headers(tmp_path):
    """The headline use case: two files with same logical columns but
    different header names. Fuzzy reconciliation must merge them."""
    q1 = FIX / "customers_q1.csv"   # headers: Customer Name, Email, Amount
    q2 = FIX / "customers_q2.csv"   # headers: name, email, Amount
    out = tmp_path / "out.csv"
    result = merge([q1, q2], out)
    text = out.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    # Header: Source file + 3 logical columns (customer_name, email, amount)
    assert lines[0].startswith("Source file,")
    assert "customer_name" in lines[0]
    assert "email" in lines[0]
    assert "amount" in lines[0]
    # 1 header + 3 (q1) + 3 (q2) = 7 lines
    assert len(lines) == 7, f"got {len(lines)} lines: {lines}"
    # Both Alice (q1) and Dan (q2) appear in the output
    assert "Alice" in text
    assert "Dan" in text
    assert result.rows_written == 6
    assert result.row_errors == []


def test_schema_union_preserves_all_columns(tmp_path):
    """Union semantics: every column from every file appears; missing cells blank."""
    a = tmp_path / "a.csv"; a.write_text("x,y\n1,2\n", encoding="utf-8")
    b = tmp_path / "b.csv"; b.write_text("y,z\n3,4\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    merge([a, b], out)
    header = out.read_text(encoding="utf-8-sig").splitlines()[0].split(",")
    # Source file is first column, then x, y, z (union)
    assert header[0] == "Source file"
    assert "x" in header and "y" in header and "z" in header
    assert len(header) == 4  # Source file + 3 data columns


def test_isolates_corrupt_rows(tmp_path):
    """A row with wrong field count must NOT block the rest of the merge.
    Power Query 'Keep Errors' semantics: bad row to errors log, good rows merge."""
    a = tmp_path / "a.csv"
    a.write_text("a,b\n1,2\n3\n4,5\n", encoding="utf-8")  # row 2 is short
    out = tmp_path / "out.csv"
    result = merge([a], out)
    # 2 valid rows merged
    assert result.rows_written == 2
    # 1 row error: data "3" with only 1 field instead of 2
    assert len(result.row_errors) == 1
    err = result.row_errors[0]
    assert err.row_number == 3  # 1-indexed line number (1=header, 2=row1, 3=row2)
    assert err.data == ["3"]


def test_handles_semicolon_delimiter(tmp_path):
    """Excel-India `;` delimiter must be auto-detected and merged correctly."""
    a = tmp_path / "a.csv"; a.write_text("name;city\nAlice;Delhi\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    result = merge([a], out)
    text = out.read_text(encoding="utf-8-sig")
    assert "Alice" in text and "Delhi" in text
    assert result.rows_written == 1


def test_handles_tab_delimiter(tmp_path):
    """Tab-delimited files (Excel 'Save As') must be auto-detected."""
    a = tmp_path / "a.csv"; a.write_bytes(b"name\tcity\nAlice\tDelhi\n")
    out = tmp_path / "out.csv"
    result = merge([a], out)
    text = out.read_text(encoding="utf-8-sig")
    assert "Alice" in text and "Delhi" in text
    assert result.rows_written == 1


def test_strips_utf8_bom_on_input(tmp_path):
    """Excel-saved CSVs have a BOM. Must not surface as a junk first column."""
    a = tmp_path / "a.csv"; a.write_bytes(b"\xef\xbb\xbfa,b\n1,2\n")
    out = tmp_path / "out.csv"
    result = merge([a], out)
    text = out.read_text(encoding="utf-8-sig")
    # First data column header should be "a", not "\ufeffa"
    header = text.splitlines()[0].split(",")
    assert "a" in header
    assert "\ufeffa" not in "".join(header)


def test_output_is_utf8_with_bom_for_excel(tmp_path):
    """Excel needs UTF-8 BOM to render ₹ / Devanagari / accents correctly."""
    a = tmp_path / "a.csv"; a.write_text("a,b\n1,2\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    merge([a], out)
    assert out.read_bytes().startswith(b"\xef\xbb\xbf")


def test_empty_file_reported_but_does_not_block(tmp_path):
    """Empty file is a warning, not a fatal error. Other files still merge."""
    a = tmp_path / "empty.csv"; a.write_text("", encoding="utf-8")
    b = tmp_path / "good.csv"; b.write_text("x\n1\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    result = merge([a, b], out)
    # Empty file is flagged
    assert any("empty" in msg.lower() for msg in result.file_errors)
    # Good file still merged
    assert result.rows_written == 1


def test_missing_file_reported_but_does_not_block(tmp_path):
    """A nonexistent input path is reported, not a crash."""
    a = tmp_path / "ghost.csv"  # never created
    b = tmp_path / "good.csv"; b.write_text("x\n1\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    result = merge([a, b], out)
    assert any("ghost.csv" in msg for msg in result.file_errors)
    assert result.rows_written == 1


def test_handles_quoted_fields_with_embedded_delimiter(tmp_path):
    """Quoted fields with commas inside must round-trip correctly."""
    a = tmp_path / "a.csv"
    a.write_text('name,note\n"Alice","hello, world"\n', encoding="utf-8")
    out = tmp_path / "out.csv"
    result = merge([a], out)
    assert result.rows_written == 1
    text = out.read_text(encoding="utf-8-sig")
    assert "hello, world" in text


def test_custom_source_column_name(tmp_path):
    """User can rename the source-file column via the source_col parameter."""
    a = FIX / "customers_q1.csv"
    out = tmp_path / "out.csv"
    merge([a], out, source_col="Origin")
    first_line = out.read_text(encoding="utf-8-sig").splitlines()[0]
    assert first_line.startswith("Origin,")


def test_three_files_with_different_schemas_union(tmp_path):
    """Three files, each contributing different columns, all preserved."""
    a = tmp_path / "a.csv"; a.write_text("name,city\nAlice,Delhi\n", encoding="utf-8")
    b = tmp_path / "b.csv"; b.write_text("name,age\nBob,30\n", encoding="utf-8")
    c = tmp_path / "c.csv"; c.write_text("name,country\nCara,India\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    result = merge([a, b, c], out)
    header = out.read_text(encoding="utf-8-sig").splitlines()[0].split(",")
    assert "Source file" in header
    assert "name" in header
    assert "city" in header
    assert "age" in header
    assert "country" in header
    assert result.rows_written == 3


def test_returns_merge_result_dataclass(tmp_path):
    """merge() returns a MergeResult for programmatic inspection."""
    a = FIX / "customers_q1.csv"
    out = tmp_path / "out.csv"
    result = merge([a], out)
    assert isinstance(result, MergeResult)
    assert hasattr(result, "rows_written")
    assert hasattr(result, "row_errors")
    assert hasattr(result, "file_errors")


def test_no_inputs_produces_only_source_column(tmp_path):
    """Edge case: no inputs. Output is just the source column header."""
    out = tmp_path / "out.csv"
    result = merge([], out)
    text = out.read_text(encoding="utf-8-sig")
    assert text.strip() == "Source file"
    assert result.rows_written == 0


def test_excel_friendly_quoting_in_output(tmp_path):
    """Output must be readable by Excel — minimal quoting, proper escaping."""
    a = tmp_path / "a.csv"
    a.write_text('a,b\nhello,"x,y,z"\n', encoding="utf-8")
    out = tmp_path / "out.csv"
    merge([a], out)
    text = out.read_text(encoding="utf-8-sig")
    # The comma-containing field must still be a single cell in the output
    # Parse it back through csv to verify (rows[0]=header, rows[1]=data,
    # columns: 0=Source file, 1=a, 2=b)
    import csv
    import io
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["Source file", "a", "b"]
    assert rows[1][1] == "hello"      # column 'a' value
    assert rows[1][2] == "x,y,z"      # column 'b' value (comma preserved)
