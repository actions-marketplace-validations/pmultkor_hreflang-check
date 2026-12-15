"""Core data structures for hreflang-check."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

Severity = Literal["error", "warning"]
LinkSource = Literal["html", "sitemap"]


class IssueCode(str, Enum):
    """Machine-readable diagnostic codes emitted by hreflang-check."""

    MISSING_RETURN_LINK = "missing_return_link"
    MISSING_SELF_LINK = "missing_self_link"
    CANONICAL_MISMATCH = "canonical_mismatch"
    DUPLICATE_HREFLANG = "duplicate_hreflang"
    RELATIVE_URL = "relative_url"
    INVALID_HREFLANG = "invalid_hreflang"
    UNREACHABLE_TARGET = "unreachable_target"
    MISSING_X_DEFAULT = "missing_x_default"


@dataclass(frozen=True)
class HreflangLink:
    """A single hreflang alternate annotation found on a page or in a sitemap."""

    hreflang: str
    href: str
    source: LinkSource = "html"


@dataclass(frozen=True)
class PageData:
    """Parsed hreflang and canonical metadata for one URL."""

    url: str
    hreflang_links: tuple[HreflangLink, ...] = ()
    canonical: str | None = None
    status_code: int | None = 200
    redirect_to: str | None = None
    fetch_error: str | None = None
    source_path: str | None = None

    @property
    def is_reachable(self) -> bool:
        """Return True when the page loaded cleanly with HTTP 200 and no redirect."""
        return self.fetch_error is None and self.redirect_to is None and self.status_code == 200


@dataclass(frozen=True)
class Issue:
    """A single validation finding."""

    code: IssueCode
    severity: Severity
    url: str
    message: str
    hreflang: str | None = None
    target_url: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        """Serialize issue to a JSON-compatible dictionary."""
        return {
            "severity": self.severity,
            "code": self.code.value,
            "url": self.url,
            "hreflang": self.hreflang,
            "target_url": self.target_url,
            "message": self.message,
        }


@dataclass(frozen=True)
class CheckReport:
    """Aggregated validation result for a set of pages."""

    pages_checked: int
    issues: tuple[Issue, ...] = field(default_factory=tuple)
    skipped_targets: int = 0

    @property
    def error_count(self) -> int:
        """Count of findings with severity 'error'."""
        return sum(1 for issue in self.issues if issue.severity == "error")

    @property
    def warning_count(self) -> int:
        """Count of findings with severity 'warning'."""
        return sum(1 for issue in self.issues if issue.severity == "warning")

    def counts_by_code(self) -> dict[str, int]:
        """Return issue counts keyed by sorted issue code."""
        counts: dict[str, int] = {}
        for issue in self.issues:
            key = issue.code.value
            counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))

    def should_fail(self, fail_on: Literal["error", "warning", "never"]) -> bool:
        """Return True when the report crosses the requested failure threshold."""
        if fail_on == "never":
            return False
        if fail_on == "warning":
            return self.error_count > 0 or self.warning_count > 0
        return self.error_count > 0

    def to_dict(self, version: str) -> dict[str, object]:
        """Serialize report to a JSON-compatible dictionary."""
        return {
            "version": version,
            "pages_checked": self.pages_checked,
            "skipped_targets": self.skipped_targets,
            "errors": self.error_count,
            "warnings": self.warning_count,
            "counts_by_code": self.counts_by_code(),
            "issues": [issue.to_dict() for issue in self.issues],
        }
