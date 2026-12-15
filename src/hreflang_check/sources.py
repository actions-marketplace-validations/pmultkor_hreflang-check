"""Static directory and live HTTP/sitemap page loaders."""

from __future__ import annotations

import gzip
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPMessage
from pathlib import Path
from typing import IO
from urllib.parse import quote, urljoin, urlsplit

from hreflang_check.checker import extract_origin, is_absolute_http_url, normalize_url
from hreflang_check.models import HreflangLink, PageData
from hreflang_check.parser import SitemapParseError, parse_html, parse_sitemap

DEFAULT_USER_AGENT = "hreflang-check/0.1.1 (+https://github.com/pmultkor/hreflang-check)"
_MAX_HTML_BYTES = 5 * 1024 * 1024
_MAX_SITEMAP_BYTES = 20 * 1024 * 1024
_MAX_SITEMAP_COUNT = 50
_MAX_SITEMAP_DEPTH = 3


class SourceInputError(ValueError):
    """Raised when CLI source arguments, directories, or seed sitemaps are invalid."""


@dataclass(frozen=True)
class StaticSiteSpec:
    """Mapping from a base HTTP(S) URL to a local static build directory."""

    base_url: str
    origin: str
    directory: Path


@dataclass(frozen=True)
class LoadResult:
    """Loaded pages ready to be passed to :func:`hreflang_check.checker.check_pages`."""

    pages: dict[str, PageData]
    known_origins: frozenset[str] | None = None
    skipped_urls: frozenset[str] = frozenset()


def validate_http_url(url: str, *, label: str = "URL") -> str:
    """Validate that ``url`` uses ``http`` or ``https`` with a host, returning normalized URL."""
    cleaned = url.strip()
    if not is_absolute_http_url(cleaned):
        raise SourceInputError(
            f"Invalid {label} '{url}': only absolute http:// and https:// URLs are allowed."
        )
    return normalize_url(cleaned)


def parse_site_spec(spec: str) -> StaticSiteSpec:
    """Parse a ``--site ORIGIN=DIR`` argument into a validated :class:`StaticSiteSpec`."""
    if "=" not in spec:
        raise SourceInputError(
            f"Invalid --site value '{spec}': expected ORIGIN=DIR "
            "(for example https://en.example.test=./dist/en)."
        )
    raw_base, raw_dir = spec.split("=", 1)
    raw_base = raw_base.strip()
    raw_dir = raw_dir.strip()
    if not raw_base or not raw_dir:
        raise SourceInputError(
            f"Invalid --site value '{spec}': both origin URL and directory path are required."
        )

    parts = urlsplit(raw_base)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise SourceInputError(
            f"Invalid --site origin '{raw_base}': only absolute http:// and https:// origins "
            "are allowed."
        )
    if parts.query or parts.fragment:
        raise SourceInputError(
            f"Invalid --site origin '{raw_base}': query strings and fragments are not allowed."
        )

    normalized_base = normalize_url(raw_base).rstrip("/")
    origin = extract_origin(normalized_base)
    directory = Path(raw_dir)
    if not directory.exists():
        raise SourceInputError(f"Static site directory does not exist: {directory}")
    if not directory.is_dir():
        raise SourceInputError(f"Static site path is not a directory: {directory}")

    return StaticSiteSpec(base_url=normalized_base, origin=origin, directory=directory)


def _static_file_to_url(base_url: str, root: Path, file_path: Path) -> str:
    """Map a local HTML file path inside ``root`` to its canonical public URL."""
    rel_parts = file_path.relative_to(root).parts
    if not rel_parts:
        return f"{base_url}/"

    filename_lower = rel_parts[-1].lower()
    if filename_lower in ("index.html", "index.htm"):
        dir_parts = rel_parts[:-1]
        if not dir_parts:
            return normalize_url(f"{base_url}/")
        encoded_dirs = "/".join(quote(segment, safe="") for segment in dir_parts)
        return normalize_url(f"{base_url}/{encoded_dirs}/")

    encoded_path = "/".join(quote(segment, safe="") for segment in rel_parts)
    return normalize_url(f"{base_url}/{encoded_path}")


def load_static_sites(site_specs: Sequence[str]) -> LoadResult:
    """Load HTML pages from one or more ``ORIGIN=DIR`` static directories."""
    if not site_specs:
        raise SourceInputError("At least one --site ORIGIN=DIR argument is required.")

    parsed_specs = [parse_site_spec(spec) for spec in site_specs]
    pages: dict[str, PageData] = {}
    origins: set[str] = set()

    for spec in parsed_specs:
        origins.add(spec.origin)
        html_files = sorted(
            path
            for path in spec.directory.rglob("*")
            if path.is_file() and path.suffix.lower() in (".html", ".htm")
        )
        for file_path in html_files:
            url = _static_file_to_url(spec.base_url, spec.directory, file_path)
            content = file_path.read_text(encoding="utf-8", errors="replace")
            parsed = parse_html(content)
            pages[url] = PageData(
                url=url,
                hreflang_links=parsed.hreflang_links,
                canonical=parsed.canonical,
                status_code=200,
                source_path=str(file_path),
            )

    if not pages:
        raise SourceInputError("No .html or .htm files found in the specified --site directories.")

    return LoadResult(pages=pages, known_origins=frozenset(origins))


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that stops on 3xx so redirects are surfaced as HTTPError."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        return None


class _HttpOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler for sitemaps that restricts redirect targets to http/https."""

    max_redirections = 5

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if not is_absolute_http_url(newurl):
            raise urllib.error.URLError(f"Blocked redirect to non-HTTP(S) URL: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _decode_body(raw: bytes, headers: HTTPMessage, *, allow_gzip_magic: bool = False) -> str:
    """Decompress optional gzip payloads and decode text using the response charset."""
    content_encoding = (headers.get("Content-Encoding") or "").lower()
    is_gzip = "gzip" in content_encoding or (allow_gzip_magic and raw.startswith(b"\x1f\x8b"))
    payload = gzip.decompress(raw) if is_gzip else raw
    charset = headers.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def _fetch_sitemap_text(
    url: str,
    *,
    timeout: float,
    user_agent: str,
) -> str:
    """Fetch a single XML sitemap over HTTP(S), following safe HTTP(S) redirects."""
    safe_url = validate_http_url(url, label="sitemap URL")
    opener = urllib.request.build_opener(_HttpOnlyRedirectHandler())
    request = urllib.request.Request(
        safe_url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/xml,text/xml;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip",
        },
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise SourceInputError(f"Failed to fetch sitemap {safe_url}: HTTP {status}.")
            raw = response.read(_MAX_SITEMAP_BYTES + 1)
            if len(raw) > _MAX_SITEMAP_BYTES:
                raise SourceInputError(
                    f"Sitemap {safe_url} exceeds the {_MAX_SITEMAP_BYTES // (1024 * 1024)} MiB "
                    "size limit."
                )
            return _decode_body(raw, response.headers, allow_gzip_magic=True)
    except urllib.error.HTTPError as exc:
        raise SourceInputError(
            f"Failed to fetch sitemap {safe_url}: HTTP {exc.code} {exc.reason}."
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SourceInputError(f"Failed to fetch sitemap {safe_url}: {exc}.") from exc


def _fetch_live_page(
    url: str,
    *,
    timeout: float,
    user_agent: str,
    extra_links: tuple[HreflangLink, ...] = (),
) -> PageData:
    """Fetch a single live HTML page without following redirects."""
    if not is_absolute_http_url(url):
        return PageData(
            url=url,
            status_code=None,
            fetch_error="Blocked non-HTTP(S) URL.",
        )

    normalized = normalize_url(url)
    opener = urllib.request.build_opener(_NoRedirectHandler())
    request = urllib.request.Request(
        normalized,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip",
        },
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200))
            raw = response.read(_MAX_HTML_BYTES + 1)
            if len(raw) > _MAX_HTML_BYTES:
                return PageData(
                    url=normalized,
                    status_code=status,
                    fetch_error=(
                        f"Response exceeded {_MAX_HTML_BYTES // (1024 * 1024)} MiB size limit."
                    ),
                )
            html_text = _decode_body(raw, response.headers)
            parsed = parse_html(html_text)
            merged_links = _merge_links(parsed.hreflang_links, extra_links)
            return PageData(
                url=normalized,
                hreflang_links=merged_links,
                canonical=parsed.canonical,
                status_code=status,
            )
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        location = exc.headers.get("Location") if exc.headers is not None else None
        if code in (301, 302, 303, 307, 308) and location:
            resolved_redirect = urljoin(normalized, location.strip())
            return PageData(
                url=normalized,
                hreflang_links=extra_links,
                status_code=code,
                redirect_to=resolved_redirect,
            )
        return PageData(
            url=normalized,
            hreflang_links=extra_links,
            status_code=code,
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return PageData(
            url=normalized,
            hreflang_links=extra_links,
            status_code=None,
            fetch_error=str(reason),
        )


def _merge_links(
    html_links: tuple[HreflangLink, ...],
    sitemap_links: tuple[HreflangLink, ...],
) -> tuple[HreflangLink, ...]:
    """Combine HTML and sitemap hreflang links while avoiding identical duplicate entries."""
    if not sitemap_links:
        return html_links
    if not html_links:
        return sitemap_links

    seen: set[tuple[str, str]] = set()
    merged: list[HreflangLink] = []
    for link in (*html_links, *sitemap_links):
        norm_href = normalize_url(link.href) if is_absolute_http_url(link.href) else link.href
        key = (link.hreflang.strip().lower(), norm_href)
        if key not in seen:
            seen.add(key)
            merged.append(link)
    return tuple(merged)


def _collect_sitemap_entries(
    sitemap_urls: Sequence[str],
    *,
    timeout: float,
    user_agent: str,
) -> tuple[list[str], dict[str, tuple[HreflangLink, ...]]]:
    """Recursively load sitemaps and sitemap indexes, returning URL order and sitemap links."""
    queue: deque[tuple[str, int]] = deque(
        (validate_http_url(url, label="sitemap URL"), 0) for url in sitemap_urls
    )
    visited_sitemaps: set[str] = set()
    discovered_urls: list[str] = []
    discovered_set: set[str] = set()
    sitemap_links_by_url: dict[str, list[HreflangLink]] = {}

    while queue:
        current_url, depth = queue.popleft()
        if current_url in visited_sitemaps:
            continue
        if len(visited_sitemaps) >= _MAX_SITEMAP_COUNT:
            break
        visited_sitemaps.add(current_url)

        xml_text = _fetch_sitemap_text(current_url, timeout=timeout, user_agent=user_agent)
        try:
            parsed = parse_sitemap(xml_text)
        except SitemapParseError as exc:
            raise SourceInputError(f"Failed to parse sitemap {current_url}: {exc}") from exc

        if parsed.kind == "sitemapindex":
            if depth >= _MAX_SITEMAP_DEPTH:
                continue
            for child in parsed.child_sitemaps:
                if is_absolute_http_url(child):
                    child_norm = normalize_url(child)
                    if child_norm not in visited_sitemaps:
                        queue.append((child_norm, depth + 1))
            continue

        for entry in parsed.urls:
            if not is_absolute_http_url(entry.loc):
                continue
            loc_norm = normalize_url(entry.loc)
            if loc_norm not in discovered_set:
                discovered_set.add(loc_norm)
                discovered_urls.append(loc_norm)
            if entry.hreflang_links:
                sitemap_links_by_url.setdefault(loc_norm, []).extend(entry.hreflang_links)

    frozen_links = {url: tuple(links) for url, links in sitemap_links_by_url.items()}
    return discovered_urls, frozen_links


def load_live_sources(
    *,
    sitemaps: Sequence[str] = (),
    urls: Sequence[str] = (),
    max_pages: int = 100,
    timeout: float = 10.0,
    workers: int = 5,
    user_agent: str = DEFAULT_USER_AGENT,
) -> LoadResult:
    """Fetch live pages from ``--sitemap`` and/or ``--url``, plus discovered hreflang targets."""
    if not sitemaps and not urls:
        raise SourceInputError("Provide at least one --sitemap or --url in live mode.")
    if max_pages < 1:
        raise SourceInputError("--max-pages must be at least 1.")
    if timeout <= 0:
        raise SourceInputError("--timeout must be greater than 0.")
    if workers < 1:
        raise SourceInputError("--workers must be at least 1.")

    seed_order: list[str] = []
    seed_seen: set[str] = set()

    for raw_url in urls:
        norm = validate_http_url(raw_url, label="URL")
        if norm not in seed_seen:
            seed_seen.add(norm)
            seed_order.append(norm)

    sitemap_links: dict[str, tuple[HreflangLink, ...]] = {}
    if sitemaps:
        sitemap_urls, sitemap_links = _collect_sitemap_entries(
            sitemaps, timeout=timeout, user_agent=user_agent
        )
        for norm in sitemap_urls:
            if norm not in seed_seen:
                seed_seen.add(norm)
                seed_order.append(norm)

    if not seed_order:
        raise SourceInputError("No valid http:// or https:// page URLs found to check.")

    pages: dict[str, PageData] = {}
    pending: deque[str] = deque(seed_order)
    queued_or_done: set[str] = set(seed_order)
    skipped: set[str] = set()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        while pending and len(pages) < max_pages:
            remaining_budget = max_pages - len(pages)
            batch: list[str] = []
            while pending and len(batch) < remaining_budget:
                batch.append(pending.popleft())

            futures = [
                executor.submit(
                    _fetch_live_page,
                    target_url,
                    timeout=timeout,
                    user_agent=user_agent,
                    extra_links=sitemap_links.get(target_url, ()),
                )
                for target_url in batch
            ]

            for future in futures:
                page = future.result()
                pages[page.url] = page
                if not page.is_reachable:
                    continue
                for link in page.hreflang_links:
                    if not is_absolute_http_url(link.href):
                        continue
                    target = normalize_url(link.href)
                    if target not in queued_or_done:
                        queued_or_done.add(target)
                        pending.append(target)

    while pending:
        skipped.add(pending.popleft())

    return LoadResult(pages=pages, known_origins=None, skipped_urls=frozenset(skipped))
