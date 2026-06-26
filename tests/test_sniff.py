"""Tests for multistitch.sniff — file-format auto-detection."""

from pathlib import Path

from multistitch.sniff import SniffInfo, sniff


FIX = Path(__file__).parent / "fixtures"


def test_returns_sniff_info_dataclass(tmp_path):
    p = tmp_path / "x.csv"; p.write_text("a,b\n1,2\n", encoding="utf-8")
    info = sniff(p)
    assert isinstance(info, SniffInfo)


def test_detects_comma_delimiter(tmp_path):
    p = tmp_path / "x.csv"; p.write_text("a,b\n1,2\n", encoding="utf-8")
    assert sniff(p).delimiter == ","


def test_detects_semicolon_delimiter(tmp_path):
    """Excel-India exports use ; as delimiter. Must auto-detect."""
    p = tmp_path / "x.csv"; p.write_text("a;b\n1;2\n", encoding="utf-8")
    assert sniff(p).delimiter == ";"


def test_detects_tab_delimiter(tmp_path):
    p = tmp_path / "x.csv"; p.write_text("a\tb\n1\t2\n", encoding="utf-8")
    assert sniff(p).delimiter == "\t"


def test_detects_utf8_bom(tmp_path):
    """Files saved by Excel often start with a UTF-8 BOM (\\xef\\xbb\\xbf)."""
    # \\xef\\xbb\\xbf is the UTF-8 BOM. write_bytes prevents newline translation.
    p = tmp_path / "x.csv"; p.write_bytes(b"\xef\xbb\xbfa,b\n1,2\n")
    info = sniff(p)
    assert info.has_bom is True


def test_no_bom_for_plain_utf8(tmp_path):
    p = tmp_path / "x.csv"; p.write_bytes(b"a,b\n1,2\n")
    assert sniff(p).has_bom is False


def test_detects_crlf_line_endings(tmp_path):
    """Windows / Excel saves use CRLF. Don't break on those."""
    p = tmp_path / "x.csv"; p.write_bytes(b"a,b\r\n1,2\r\n")
    assert sniff(p).line_ending == "\r\n"


def test_detects_lf_line_endings(tmp_path):
    # write_bytes preserves LF; write_text on Windows would silently translate to CRLF.
    p = tmp_path / "x.csv"; p.write_bytes(b"a,b\n1,2\n")
    assert sniff(p).line_ending == "\n"


def test_handles_latin1_fallback(tmp_path):
    """Non-UTF-8 files (e.g. Café) must not crash; fallback to cp1252 / latin-1."""
    p = tmp_path / "x.csv"; p.write_bytes(b"a,b\nCaf\xe9,Paris\n")
    info = sniff(p)
    assert info.encoding in ("latin-1", "cp1252")
