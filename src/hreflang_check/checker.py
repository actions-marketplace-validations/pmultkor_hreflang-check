"""Core hreflang graph validator."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from urllib.parse import urljoin, urlsplit, urlunsplit

from hreflang_check.bcp47 import validate_hreflang
from hreflang_check.models import CheckReport, Issue, IssueCode, PageData


def is_absolute_http_url(url: str) -> bool:
    """Return True when ``url`` is an absolute ``http://`` or ``https://`` URL."""
    cleaned = url.strip()
    if not cleaned:
        return False
    parts = urlsplit(cleaned)
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def normalize_url(url: str) -> str:
    """Normalize an absolute HTTP(S) URL for comparison without stripping path slashes."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"

    port = parts.port
    include_port = port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    )
    netloc = f"{host}:{port}" if include_port else host
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def extract_origin(url: str) -> str:
    """Return the normalized ``scheme://host[:port]`` origin of an absolute HTTP(S) URL."""
    parts = urlsplit(normalize_url(url))
    return f"{parts.scheme}://{parts.netloc}"


def _format_unreachability(page: PageData, *, as_target: bool) -> str:
    """Describe why a page could not be validated cleanly."""
    subject = f"Hreflang target {page.url}" if as_target else f"Page {page.url}"
    if page.redirect_to is not None:
        status = f"HTTP {page.status_code}" if page.status_code is not None else "redirect"
        return f"{subject} redirected ({status}) to {page.redirect_to}."
    if page.fetch_error is not None:
        return f"{subject} could not be reached: {page.fetch_error}."
    if page.status_code is not None:
        return f"{subject} returned HTTP {page.status_code} (expected 200)."
    return f"{subject} could not be reached."


def _normalize_page_collection(
    pages: Iterable[PageData] | Mapping[str, PageData],
) -> dict[str, PageData]:
    """Build a normalized-URL map from a sequence or mapping of ``PageData``."""
    page_list = pages.values() if isinstance(pages, Mapping) else pages
    normalized: dict[str, PageData] = {}
    for page in page_list:
        key = normalize_url(page.url) if is_absolute_http_url(page.url) else page.url.strip()
        normalized[key] = PageData(
            url=key,
            hreflang_links=page.hreflang_links,
            canonical=page.canonical,
            status_code=page.status_code,
            redirect_to=page.redirect_to,
            fetch_error=page.fetch_error,
            source_path=page.source_path,
        )
    return normalized


def check_pages(
    pages: Iterable[PageData] | Mapping[str, PageData],
    *,
    known_origins: AbstractSet[str] | None = None,
    skipped_urls: AbstractSet[str] | None = None,
) -> CheckReport:
    """Validate hreflang annotations across a collection of pages.

    Parameters
    ----------
    pages:
        Parsed pages (same-domain or cross-domain).
    known_origins:
        Optional set of normalized ``scheme://host[:port]`` origins belonging to loaded
        static directories. Missing targets within these origins are reported as
        ``unreachable_target`` instead of external unverified return links.
    skipped_urls:
        Optional set of target URLs that were not fetched (e.g. because ``--max-pages``
        was reached). These targets are not flagged as missing return links.
    """
    page_map = _normalize_page_collection(pages)
    origins_set = (
        {extract_origin(origin) for origin in known_origins} if known_origins is not None else None
    )
    skipped_set = {
        normalize_url(u) if is_absolute_http_url(u) else u.strip() for u in (skipped_urls or ())
    }

    # Precompute absolute targets per reachable page for return-link checks.
    targets_by_page: dict[str, set[str]] = {}
    for page_url, page in page_map.items():
        if not page.is_reachable:
            continue
        targets_by_page[page_url] = {
            normalize_url(link.href)
            for link in page.hreflang_links
            if is_absolute_http_url(link.href)
        }

    issues: list[Issue] = []
    reported_unreachable_targets: set[str] = set()
    skipped_targets_hit: set[str] = set()

    for page_url in sorted(page_map):
        page = page_map[page_url]
        if not page.is_reachable:
            continue
        if not page.hreflang_links:
            continue

        links_by_tag: dict[str, set[str]] = {}
        tags_by_target: dict[str, list[str]] = {}
        has_x_default = False

        for link in page.hreflang_links:
            tag_raw = link.hreflang.strip()
            tag_lower = tag_raw.lower()
            if tag_lower == "x-default":
                has_x_default = True

            tag_result = validate_hreflang(tag_raw)
            if not tag_result.is_valid:
                issues.append(
                    Issue(
                        code=IssueCode.INVALID_HREFLANG,
                        severity="error",
                        url=page_url,
                        hreflang=tag_raw,
                        target_url=link.href.strip() or None,
                        message=tag_result.error or f"Invalid hreflang tag '{tag_raw}'.",
                    )
                )

            if not is_absolute_http_url(link.href):
                issues.append(
                    Issue(
                        code=IssueCode.RELATIVE_URL,
                        severity="error",
                        url=page_url,
                        hreflang=tag_raw or None,
                        target_url=link.href.strip() or None,
                        message=(
                            f"Hreflang URL '{link.href}' must be an absolute "
                            "http:// or https:// URL."
                        ),
                    )
                )
                continue

            norm_target = normalize_url(link.href)
            if tag_lower:
                links_by_tag.setdefault(tag_lower, set()).add(norm_target)
            tags_by_target.setdefault(norm_target, []).append(tag_raw or "<empty>")

        # Check duplicate hreflang codes pointing to different URLs on the same page.
        for tag_lower in sorted(links_by_tag):
            target_urls = sorted(links_by_tag[tag_lower])
            if len(target_urls) > 1:
                issues.append(
                    Issue(
                        code=IssueCode.DUPLICATE_HREFLANG,
                        severity="error",
                        url=page_url,
                        hreflang=tag_lower,
                        message=(
                            f"Duplicate hreflang '{tag_lower}' points to different URLs: "
                            f"{', '.join(target_urls)}."
                        ),
                    )
                )

        # Check self-referencing hreflang link.
        if page_url not in tags_by_target:
            issues.append(
                Issue(
                    code=IssueCode.MISSING_SELF_LINK,
                    severity="error",
                    url=page_url,
                    message=(
                        f"Page declares hreflang annotations without a self-referencing link "
                        f"to {page_url}."
                    ),
                )
            )

        # Check x-default fallback (warning).
        if not has_x_default:
            issues.append(
                Issue(
                    code=IssueCode.MISSING_X_DEFAULT,
                    severity="warning",
                    url=page_url,
                    message=("Page declares hreflang annotations without an 'x-default' fallback."),
                )
            )

        # Check whether the page itself is non-canonical while declaring hreflang links.
        if page.canonical:
            resolved_canonical = urljoin(page_url, page.canonical.strip())
            if is_absolute_http_url(resolved_canonical):
                norm_canonical = normalize_url(resolved_canonical)
                if norm_canonical != page_url:
                    issues.append(
                        Issue(
                            code=IssueCode.CANONICAL_MISMATCH,
                            severity="error",
                            url=page_url,
                            target_url=norm_canonical,
                            message=(
                                f"Page declares canonical {norm_canonical} instead of itself "
                                f"({page_url}) while declaring hreflang links."
                            ),
                        )
                    )

        # Check outgoing hreflang targets (reciprocity, reachability, target canonical).
        for target_url in sorted(tags_by_target):
            if target_url == page_url:
                continue
            tag_label = ", ".join(dict.fromkeys(tags_by_target[target_url]))

            if target_url in page_map:
                target_page = page_map[target_url]
                if not target_page.is_reachable:
                    reported_unreachable_targets.add(target_url)
                    issues.append(
                        Issue(
                            code=IssueCode.UNREACHABLE_TARGET,
                            severity="error",
                            url=page_url,
                            hreflang=tag_label,
                            target_url=target_url,
                            message=_format_unreachability(target_page, as_target=True),
                        )
                    )
                    continue

                if page_url not in targets_by_page.get(target_url, set()):
                    issues.append(
                        Issue(
                            code=IssueCode.MISSING_RETURN_LINK,
                            severity="error",
                            url=page_url,
                            hreflang=tag_label,
                            target_url=target_url,
                            message=(f"Target page {target_url} does not link back to {page_url}."),
                        )
                    )

                if target_page.canonical:
                    resolved_target_canonical = urljoin(target_url, target_page.canonical.strip())
                    if is_absolute_http_url(resolved_target_canonical):
                        norm_target_canonical = normalize_url(resolved_target_canonical)
                        if norm_target_canonical != target_url:
                            issues.append(
                                Issue(
                                    code=IssueCode.CANONICAL_MISMATCH,
                                    severity="error",
                                    url=page_url,
                                    hreflang=tag_label,
                                    target_url=target_url,
                                    message=(
                                        f"Target page {target_url} declares canonical "
                                        f"{norm_target_canonical} instead of {target_url}."
                                    ),
                                )
                            )
                continue

            if target_url in skipped_set:
                skipped_targets_hit.add(target_url)
                continue

            target_origin = extract_origin(target_url)
            if origins_set is not None and target_origin in origins_set:
                issues.append(
                    Issue(
                        code=IssueCode.UNREACHABLE_TARGET,
                        severity="error",
                        url=page_url,
                        hreflang=tag_label,
                        target_url=target_url,
                        message=(
                            f"Hreflang target {target_url} was not found in the static site "
                            f"for {target_origin}."
                        ),
                    )
                )
            elif origins_set is not None:
                issues.append(
                    Issue(
                        code=IssueCode.MISSING_RETURN_LINK,
                        severity="error",
                        url=page_url,
                        hreflang=tag_label,
                        target_url=target_url,
                        message=(
                            f"Target page {target_url} is outside the loaded static sites; "
                            f"pass --site {target_origin}=<dir> to verify its return link."
                        ),
                    )
                )
            else:
                issues.append(
                    Issue(
                        code=IssueCode.MISSING_RETURN_LINK,
                        severity="error",
                        url=page_url,
                        hreflang=tag_label,
                        target_url=target_url,
                        message=(
                            f"Target page {target_url} was not present in the checked pages; "
                            f"return link to {page_url} could not be verified."
                        ),
                    )
                )

    # Report any unreachable seed pages that were not already flagged as another page's target.
    for page_url in sorted(page_map):
        page = page_map[page_url]
        if not page.is_reachable and page_url not in reported_unreachable_targets:
            issues.append(
                Issue(
                    code=IssueCode.UNREACHABLE_TARGET,
                    severity="error",
                    url=page_url,
                    message=_format_unreachability(page, as_target=False),
                )
            )

    issues.sort(
        key=lambda item: (
            0 if item.severity == "error" else 1,
            item.url,
            item.code.value,
            item.hreflang or "",
            item.target_url or "",
            item.message,
        )
    )

    return CheckReport(
        pages_checked=len(page_map),
        issues=tuple(issues),
        skipped_targets=len(skipped_targets_hit),
    )
