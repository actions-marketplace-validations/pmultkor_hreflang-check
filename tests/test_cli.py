"""Tests for the CLI entry point, formatters, exit codes, and bundled examples."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

from hreflang_check.cli import run_cli

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cli_valid_example_exits_zero() -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = run_cli(
        [
            "--site",
            f"https://en.example.test={REPO_ROOT / 'examples' / 'valid' / 'en'}",
            "--site",
            f"https://de.example.test={REPO_ROOT / 'examples' / 'valid' / 'de'}",
        ],
        stdout=stdout,
        stderr=stderr,
    )
    assert code == 0
    assert stderr.getvalue() == ""
    output = stdout.getvalue()
    assert "Pages checked : 4" in output
    assert "Errors        : 0" in output
    assert "OK: no issues found." in output


def test_cli_broken_cross_domain_example_exits_one_and_json() -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = run_cli(
        [
            "--site",
            f"https://en.example.test={REPO_ROOT / 'examples' / 'broken-cross-domain' / 'en'}",
            "--site",
            f"https://de.example.test={REPO_ROOT / 'examples' / 'broken-cross-domain' / 'de'}",
            "--format",
            "json",
        ],
        stdout=stdout,
        stderr=stderr,
    )
    assert code == 1
    assert stderr.getvalue() == ""
    payload = json.loads(stdout.getvalue())
    assert payload["pages_checked"] == 4
    assert payload["errors"] == 4
    assert payload["warnings"] == 1
    codes = set(payload["counts_by_code"])
    assert codes == {
        "canonical_mismatch",
        "invalid_hreflang",
        "missing_return_link",
        "missing_x_default",
    }


def test_cli_fail_on_modes_and_github_output(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        '<link rel="alternate" hreflang="en" href="https://en.example.test/">',
        encoding="utf-8",
    )
    gh_out = tmp_path / "github_output.txt"

    # Only warning (missing_x_default): passes on --fail-on error, fails on --fail-on warning.
    assert (
        run_cli(
            [
                "--site",
                f"https://en.example.test={site_dir}",
                "--fail-on",
                "error",
                "--github-output",
                str(gh_out),
            ],
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 0
    )
    assert (
        run_cli(
            ["--site", f"https://en.example.test={site_dir}", "--fail-on", "warning"],
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 1
    )
    assert (
        run_cli(
            ["--site", f"https://en.example.test={site_dir}", "--fail-on", "never"],
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 0
    )
    gh_text = gh_out.read_text(encoding="utf-8")
    assert "errors=0\n" in gh_text
    assert "warnings=1\n" in gh_text
    assert "pages-checked=1\n" in gh_text


def test_cli_input_errors_exit_two() -> None:
    assert run_cli([], stdout=io.StringIO(), stderr=io.StringIO()) == 2
    assert (
        run_cli(
            [
                "--site",
                f"https://en.example.test={REPO_ROOT / 'examples' / 'valid' / 'en'}",
                "--url",
                "https://en.example.test/",
            ],
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 2
    )
    assert (
        run_cli(
            ["--url", "file:///etc/hosts"],
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 2
    )


def test_module_entrypoint_via_pythonpath() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "hreflang_check",
            "--site",
            f"https://en.example.test={REPO_ROOT / 'examples' / 'valid' / 'en'}",
            "--site",
            f"https://de.example.test={REPO_ROOT / 'examples' / 'valid' / 'de'}",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
    assert "OK: no issues found." in proc.stdout
