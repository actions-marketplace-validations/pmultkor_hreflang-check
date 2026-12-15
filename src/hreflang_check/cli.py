"""Command-line interface and report formatters for hreflang-check."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, TextIO

from hreflang_check import __version__
from hreflang_check.checker import check_pages
from hreflang_check.models import CheckReport
from hreflang_check.sources import SourceInputError, load_live_sources, load_static_sites

OutputFormat = Literal["text", "json"]
FailOn = Literal["error", "warning", "never"]


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the ``hreflang-check`` CLI."""
    parser = argparse.ArgumentParser(
        prog="hreflang-check",
        description=(
            "Validate hreflang reciprocity, canonical alignment, and BCP 47 tags "
            "for static site directories or live URLs/sitemaps."
        ),
    )

    source_group = parser.add_argument_group(
        "input sources",
        "Use --site for static builds OR --sitemap / --url for live HTTP checks.",
    )
    source_group.add_argument(
        "--site",
        action="append",
        default=[],
        metavar="ORIGIN=DIR",
        help="Static site mapping (repeatable for cross-domain validation).",
    )
    source_group.add_argument(
        "--sitemap",
        action="append",
        default=[],
        metavar="URL",
        help="XML sitemap or sitemap index URL (repeatable).",
    )
    source_group.add_argument(
        "--url",
        action="append",
        default=[],
        metavar="URL",
        help="Live page URL to check (repeatable).",
    )

    output_group = parser.add_argument_group("output and exit codes")
    output_group.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report output format (default: text).",
    )
    output_group.add_argument(
        "--fail-on",
        choices=("error", "warning", "never"),
        default="error",
        help="Exit with code 1 when issues at or above this severity exist (default: error).",
    )
    output_group.add_argument(
        "--github-output",
        default=None,
        metavar="PATH",
        help=argparse.SUPPRESS,
    )

    live_group = parser.add_argument_group("live HTTP options")
    live_group.add_argument(
        "--max-pages",
        type=int,
        default=100,
        metavar="N",
        help="Maximum number of live pages to fetch (default: 100).",
    )
    live_group.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        metavar="SECONDS",
        help="HTTP timeout per request in seconds (default: 10.0).",
    )
    live_group.add_argument(
        "--workers",
        type=int,
        default=5,
        metavar="N",
        help="Concurrent HTTP worker threads (default: 5).",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def format_text_report(report: CheckReport) -> str:
    """Render a crisp, human-readable text report for terminals and CI logs."""
    lines: list[str] = [
        "hreflang-check summary",
        "----------------------",
        f"Pages checked : {report.pages_checked}",
        f"Errors        : {report.error_count}",
        f"Warnings      : {report.warning_count}",
    ]
    if report.skipped_targets > 0:
        lines.append(f"Skipped       : {report.skipped_targets} (reached --max-pages)")

    if not report.issues:
        lines.append("")
        lines.append("OK: no issues found.")
        return "\n".join(lines) + "\n"

    lines.append("")
    lines.append("Findings")
    lines.append("--------")
    for issue in report.issues:
        badge = "ERROR" if issue.severity == "error" else "WARNING"
        lines.append(f"[{badge}] {issue.code.value}")
        lines.append(f"  Page   : {issue.url}")
        if issue.hreflang is not None and issue.target_url is not None:
            lines.append(f"  Tag    : {issue.hreflang} -> {issue.target_url}")
        elif issue.hreflang is not None:
            lines.append(f"  Tag    : {issue.hreflang}")
        elif issue.target_url is not None:
            lines.append(f"  Target : {issue.target_url}")
        lines.append(f"  Detail : {issue.message}")
        lines.append("")

    lines.append("Summary by check")
    lines.append("----------------")
    counts = report.counts_by_code()
    severities_by_code: dict[str, str] = {}
    for issue in report.issues:
        severities_by_code[issue.code.value] = issue.severity

    width = max(len(code) for code in counts)
    for code, count in counts.items():
        label = "warning" if severities_by_code.get(code) == "warning" else "error"
        lines.append(f"  {code.ljust(width)}  {count} {label}(s)")

    return "\n".join(lines) + "\n"


def format_json_report(report: CheckReport) -> str:
    """Render a structured JSON report."""
    return json.dumps(report.to_dict(__version__), indent=2, sort_keys=False) + "\n"


def _write_github_outputs(path_str: str, report: CheckReport) -> None:
    """Append GitHub Actions step outputs for ``errors``, ``warnings``, and ``pages-checked``."""
    output_path = Path(path_str)
    with output_path.open("a", encoding="utf-8") as handle:
        handle.write(f"errors={report.error_count}\n")
        handle.write(f"warnings={report.warning_count}\n")
        handle.write(f"pages-checked={report.pages_checked}\n")


def run_cli(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Execute the CLI and return exit code 0 (pass), 1 (findings), or 2 (input error)."""
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr

    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2

    has_static = bool(args.site)
    has_live = bool(args.sitemap or args.url)

    if not has_static and not has_live:
        print(
            "hreflang-check: error: specify at least one --site, --sitemap, or --url.",
            file=err,
        )
        return 2

    if has_static and has_live:
        print(
            "hreflang-check: error: --site cannot be combined with --sitemap or --url.",
            file=err,
        )
        return 2

    try:
        if has_static:
            loaded = load_static_sites(args.site)
        else:
            loaded = load_live_sources(
                sitemaps=args.sitemap,
                urls=args.url,
                max_pages=args.max_pages,
                timeout=args.timeout,
                workers=args.workers,
            )
    except SourceInputError as exc:
        print(f"hreflang-check: error: {exc}", file=err)
        return 2

    report = check_pages(
        loaded.pages,
        known_origins=loaded.known_origins,
        skipped_urls=loaded.skipped_urls,
    )

    if args.github_output:
        try:
            _write_github_outputs(args.github_output, report)
        except OSError as exc:
            print(f"hreflang-check: error: failed to write GitHub outputs: {exc}", file=err)
            return 2

    output_format: OutputFormat = args.format
    if output_format == "json":
        out.write(format_json_report(report))
    else:
        out.write(format_text_report(report))

    fail_on: FailOn = args.fail_on
    return 1 if report.should_fail(fail_on) else 0


def main() -> None:
    """Console script entry point."""
    raise SystemExit(run_cli())
