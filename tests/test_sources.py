"""Tests for static directory and live HTTP/sitemap loaders."""

from __future__ import annotations

import gzip
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from hreflang_check.checker import check_pages
from hreflang_check.models import IssueCode
from hreflang_check.sources import (
    DEFAULT_USER_AGENT,
    SourceInputError,
    load_live_sources,
    load_static_sites,
    parse_site_spec,
)


def test_parse_site_spec_errors(tmp_path: Path) -> None:
    with pytest.raises(SourceInputError):
        parse_site_spec("https://en.example.test")
    with pytest.raises(SourceInputError):
        parse_site_spec(f"file:///tmp={tmp_path}")
    with pytest.raises(SourceInputError):
        parse_site_spec(f"https://en.example.test?a=1={tmp_path}")
    with pytest.raises(SourceInputError):
        parse_site_spec(f"https://en.example.test={tmp_path / 'does-not-exist'}")


def test_load_static_sites_maps_urls_cleanly(tmp_path: Path) -> None:
    en_dir = tmp_path / "en"
    (en_dir / "pricing").mkdir(parents=True)
    (en_dir / "index.html").write_text(
        '<link rel="alternate" hreflang="en" href="https://en.example.test/">',
        encoding="utf-8",
    )
    (en_dir / "pricing" / "index.html").write_text(
        '<link rel="canonical" href="https://en.example.test/pricing/">',
        encoding="utf-8",
    )
    (en_dir / "about.html").write_text("<title>About</title>", encoding="utf-8")

    loaded = load_static_sites([f"https://en.example.test={en_dir}"])
    assert set(loaded.pages) == {
        "https://en.example.test/",
        "https://en.example.test/pricing/",
        "https://en.example.test/about.html",
    }
    assert loaded.known_origins == frozenset({"https://en.example.test"})


def test_load_static_sites_empty_directory_fails(tmp_path: Path) -> None:
    with pytest.raises(SourceInputError, match=r"No \.html or \.htm"):
        load_static_sites([f"https://en.example.test={tmp_path}"])


@contextmanager
def _mock_http_server(
    routes: dict[str, tuple[int, dict[str, str], bytes]],
    seen_user_agents: list[str],
) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen_user_agents.append(self.headers.get("User-Agent", ""))
            status, headers, body = routes.get(
                self.path, (404, {"Content-Type": "text/plain"}, b"Not found")
            )
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_live_mode_discovers_targets_and_catches_redirect_and_404() -> None:
    seen_ua: list[str] = []

    def make_routes(base: str) -> dict[str, tuple[int, dict[str, str], bytes]]:
        return {
            "/en/": (
                200,
                {"Content-Type": "text/html; charset=utf-8"},
                (
                    f'<link rel="canonical" href="{base}/en/">'
                    f'<link rel="alternate" hreflang="en" href="{base}/en/">'
                    f'<link rel="alternate" hreflang="de" href="{base}/de/">'
                    f'<link rel="alternate" hreflang="fr" href="{base}/fr-old/">'
                    f'<link rel="alternate" hreflang="es" href="{base}/es-missing/">'
                    f'<link rel="alternate" hreflang="x-default" href="{base}/en/">'
                ).encode(),
            ),
            "/de/": (
                200,
                {"Content-Type": "text/html; charset=utf-8"},
                (
                    f'<link rel="canonical" href="{base}/de/">'
                    f'<link rel="alternate" hreflang="de" href="{base}/de/">'
                    f'<link rel="alternate" hreflang="en" href="{base}/en/">'
                    f'<link rel="alternate" hreflang="x-default" href="{base}/en/">'
                ).encode(),
            ),
            "/fr-old/": (
                301,
                {"Location": f"{base}/fr/"},
                b"",
            ),
        }

    routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
    with _mock_http_server(routes, seen_ua) as base:
        routes.update(make_routes(base))
        loaded = load_live_sources(urls=[f"{base}/en/"], max_pages=10, timeout=5.0, workers=2)
        report = check_pages(loaded.pages, skipped_urls=loaded.skipped_urls)

    assert DEFAULT_USER_AGENT in seen_ua
    assert report.pages_checked == 4
    assert report.error_count == 2
    assert all(issue.code == IssueCode.UNREACHABLE_TARGET for issue in report.issues)
    assert any("HTTP 301" in issue.message for issue in report.issues)
    assert any("HTTP 404" in issue.message for issue in report.issues)


def test_live_mode_sitemap_index_and_gzip_urlset() -> None:
    seen_ua: list[str] = []
    routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
    with _mock_http_server(routes, seen_ua) as base:
        sitemap_index = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<sitemap><loc>{base}/sitemap-pages.xml.gz</loc></sitemap>"
            "</sitemapindex>"
        ).encode()
        urlset = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml">'
            f"<url><loc>{base}/en/</loc>"
            f'<xhtml:link rel="alternate" hreflang="en" href="{base}/en/"/>'
            f'<xhtml:link rel="alternate" hreflang="de" href="{base}/de/"/>'
            f'<xhtml:link rel="alternate" hreflang="x-default" href="{base}/en/"/>'
            "</url>"
            f"<url><loc>{base}/de/</loc>"
            f'<xhtml:link rel="alternate" hreflang="de" href="{base}/de/"/>'
            f'<xhtml:link rel="alternate" hreflang="en" href="{base}/en/"/>'
            f'<xhtml:link rel="alternate" hreflang="x-default" href="{base}/en/"/>'
            "</url>"
            "</urlset>"
        ).encode()
        routes["/sitemap.xml"] = (200, {"Content-Type": "application/xml"}, sitemap_index)
        routes["/sitemap-pages.xml.gz"] = (
            200,
            {"Content-Type": "application/octet-stream"},
            gzip.compress(urlset),
        )
        routes["/en/"] = (
            200,
            {"Content-Type": "text/html"},
            f'<link rel="canonical" href="{base}/en/">'.encode(),
        )
        routes["/de/"] = (
            200,
            {"Content-Type": "text/html"},
            f'<link rel="canonical" href="{base}/de/">'.encode(),
        )

        loaded = load_live_sources(sitemaps=[f"{base}/sitemap.xml"], max_pages=10, workers=2)
        report = check_pages(loaded.pages, skipped_urls=loaded.skipped_urls)

    assert report.pages_checked == 2
    assert report.error_count == 0
    assert report.warning_count == 0


def test_live_mode_respects_max_pages_and_scheme_check() -> None:
    with pytest.raises(SourceInputError, match="http:// and https://"):
        load_live_sources(urls=["file:///etc/passwd"])
    with pytest.raises(SourceInputError, match="http:// and https://"):
        load_live_sources(sitemaps=["ftp://example.test/sitemap.xml"])

    seen_ua: list[str] = []
    routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
    with _mock_http_server(routes, seen_ua) as base:
        routes["/en/"] = (
            200,
            {"Content-Type": "text/html"},
            (
                f'<link rel="alternate" hreflang="en" href="{base}/en/">'
                f'<link rel="alternate" hreflang="de" href="{base}/de/">'
                f'<link rel="alternate" hreflang="x-default" href="{base}/en/">'
            ).encode(),
        )
        loaded = load_live_sources(urls=[f"{base}/en/"], max_pages=1, workers=1)
        report = check_pages(loaded.pages, skipped_urls=loaded.skipped_urls)

    assert report.pages_checked == 1
    assert report.skipped_targets == 1
    assert report.error_count == 0
