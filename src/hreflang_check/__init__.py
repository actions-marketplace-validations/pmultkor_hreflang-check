"""Zero-dependency hreflang validator for static sites, live URLs, and XML sitemaps."""

from __future__ import annotations

__version__ = "0.1.0"

from hreflang_check.bcp47 import TagValidationResult, normalize_hreflang, validate_hreflang
from hreflang_check.checker import check_pages, extract_origin, is_absolute_http_url, normalize_url
from hreflang_check.models import CheckReport, HreflangLink, Issue, IssueCode, PageData, Severity
from hreflang_check.parser import (
    ParsedHtml,
    ParsedSitemap,
    SitemapParseError,
    SitemapUrlEntry,
    parse_html,
    parse_sitemap,
)
from hreflang_check.sources import (
    LoadResult,
    SourceInputError,
    StaticSiteSpec,
    load_live_sources,
    load_static_sites,
)

__all__ = [
    "CheckReport",
    "HreflangLink",
    "Issue",
    "IssueCode",
    "LoadResult",
    "PageData",
    "ParsedHtml",
    "ParsedSitemap",
    "Severity",
    "SitemapParseError",
    "SitemapUrlEntry",
    "SourceInputError",
    "StaticSiteSpec",
    "TagValidationResult",
    "__version__",
    "check_pages",
    "extract_origin",
    "is_absolute_http_url",
    "load_live_sources",
    "load_static_sites",
    "normalize_hreflang",
    "normalize_url",
    "parse_html",
    "parse_sitemap",
    "validate_hreflang",
]
