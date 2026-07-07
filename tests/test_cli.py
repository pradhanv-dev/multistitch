"""Tests for multistitch.cli — the argparse-based command-line entry point.

The CLI shells out to itself via subprocess so we test the actual user-facing
behavior (argparse parsing + process exit codes + stdout/stderr).
"""

import subprocess
import sys
from pathlib import Path


PYTHON = sys.executable  # the python running these tests


def run_cli(*args, cwd=None):
    """Invoke `python -m multistitch <args>` and return CompletedProcess."""
    return subprocess.run(
        [PYTHON, "-m", "multistitch", *args],
        capture_output=True,
        text=True,
        cwd=cwd or Path(__file__).parent.parent,
    )


# ---------- basic merge subcommand ----------


def test_cli_merge_two_files(tmp_path):
    a = tmp_path / "a.csv"; a.write_text("name\nAlice\n", encoding="utf-8")
    b = tmp_path / "b.csv"; b.write_text("name\nBob\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    r = run_cli("merge", str(a), str(b), "-o", str(out))
    assert r.returncode == 0, f"stderr: {r.stderr}"
    text = out.read_text(encoding="utf-8-sig")
    assert "Source file" in text.splitlines()[0]
    assert "Alice" in text and "Bob" in text


def test_cli_merge_with_no_subcommand_exits_nonzero():
    r = run_cli()
    # argparse with required subcommand exits with code 2
    assert r.returncode != 0


def test_cli_merge_help_shows_options():
    r = run_cli("merge", "--help")
    assert r.returncode == 0
    # Spot-check the key flags are documented
    assert "--source-col" in r.stdout
    assert "--threshold" in r.stdout
    assert "--errors" in r.stdout


def test_cli_merge_custom_source_col(tmp_path):
    a = tmp_path / "a.csv"; a.write_text("x\n1\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    r = run_cli("merge", str(a), "-o", str(out), "--source-col", "Origin")
    assert r.returncode == 0, r.stderr
    first_line = out.read_text(encoding="utf-8-sig").splitlines()[0]
    assert first_line.startswith("Origin,")


def test_cli_merge_writes_row_errors_when_requested(tmp_path):
    a = tmp_path / "a.csv"
    a.write_text("a,b\n1,2\n3\n4,5\n", encoding="utf-8")  # row 2 is short
    out = tmp_path / "out.csv"
    errs = tmp_path / "errors.csv"
    r = run_cli("merge", str(a), "-o", str(out), "--errors", str(errs))
    assert r.returncode == 0, r.stderr
    assert errs.exists()
    err_text = errs.read_text(encoding="utf-8-sig")
    # Error file should mention the bad row
    assert "expected 2 fields, got 1" in err_text
    assert str(a) in err_text


def test_cli_merge_threshold_flag_respected(tmp_path):
    """Lower threshold merges more aggressively."""
    a = tmp_path / "a.csv"; a.write_text("Customer Name\nAlice\n", encoding="utf-8")
    b = tmp_path / "b.csv"; b.write_text("name\nBob\n", encoding="utf-8")
    out_low = tmp_path / "low.csv"
    out_high = tmp_path / "high.csv"

    # threshold 0.1 -> merges
    r1 = run_cli("merge", str(a), str(b), "-o", str(out_low), "--threshold", "0.1")
    assert r1.returncode == 0
    low_header = out_low.read_text(encoding="utf-8-sig").splitlines()[0].split(",")
    assert "customer_name" in low_header

    # threshold 0.99 -> keeps separate
    r2 = run_cli("merge", str(a), str(b), "-o", str(out_high), "--threshold", "0.99")
    assert r2.returncode == 0
    high_header = out_high.read_text(encoding="utf-8-sig").splitlines()[0].split(",")
    assert "customer_name" in high_header
    assert "name" in high_header  # kept separate


def test_cli_merge_missing_input_reports_error(tmp_path):
    out = tmp_path / "out.csv"
    r = run_cli("merge", str(tmp_path / "ghost.csv"), "-o", str(out))
    # Should still exit 0 (warnings, not fatal) but write the warning to stderr
    assert "ghost.csv" in r.stderr


def test_cli_merge_summarizes_result_on_stderr(tmp_path):
    a = tmp_path / "a.csv"; a.write_text("x\n1\n2\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    r = run_cli("merge", str(a), "-o", str(out))
    assert r.returncode == 0
    # Summary line on stderr mentions rows merged
    assert "Merged" in r.stderr or "rows" in r.stderr.lower()


def test_cli_glob_expansion_via_python_glob(tmp_path):
    """Multiple positional args are treated as file paths or globs.

    On the CLI side, we don't shell-expand (that's the shell's job) — but we
    DO accept a glob pattern when passed via `--glob` for cross-platform use.
    """
    (tmp_path / "a.csv").write_text("x\n1\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("x\n2\n", encoding="utf-8")
    (tmp_path / "c.txt").write_text("ignore me", encoding="utf-8")  # not a .csv
    out = tmp_path / "out.csv"
    r = run_cli("merge", "--glob", str(tmp_path / "*.csv"), "-o", str(out))
    assert r.returncode == 0, r.stderr
    text = out.read_text(encoding="utf-8-sig")
    assert "1" in text and "2" in text
    # No data from c.txt
    assert "ignore me" not in text


def test_cli_version_flag_works():
    r = run_cli("--version")
    assert r.returncode == 0
    assert "multistitch" in r.stdout
    # Version is x.y.z
    import re
    assert re.search(r"\d+\.\d+\.\d+", r.stdout)


# ---------- insights flag ----------


def test_cli_merge_no_insights_flag_suppresses_narrative(tmp_path):
    a = tmp_path / "a.csv"; a.write_text("x\n1\n2\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    r = run_cli("merge", str(a), "-o", str(out), "--no-insights")
    assert r.returncode == 0, r.stderr
    # The summary line is still there (--quiet was not set)
    assert "Merged" in r.stderr
    # But the insights narrative is suppressed
    assert "MultiStitch Insights" not in r.stderr
    assert "## Column Summary" not in r.stderr


def test_cli_merge_insights_flag_writes_markdown_file(tmp_path):
    a = tmp_path / "a.csv"; a.write_text("name,amount\nAlice,100\nBob,200\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    insights_path = tmp_path / "insights.md"
    r = run_cli(
        "merge", str(a), "-o", str(out),
        "--insights", str(insights_path),
        "--no-insights",  # suppress stderr output
    )
    assert r.returncode == 0, r.stderr
    assert insights_path.exists()
    content = insights_path.read_text(encoding="utf-8")
    # Verify it has the expected structure
    assert "# MultiStitch Insights" in content
    assert "## Column Summary" in content
    assert "Insights report written to" in r.stderr
