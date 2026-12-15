"""Tests for HTML and XML sitemap parsing."""

from __future__ import annotations

import pytest

from hreflang_check.models import HreflangLink
from hreflang_check.parser import SitemapParseError, parse_html, parse_sitemap


def test_parse_html_extracts_hreflang_and_canonical() -> None:
    html = """<!doctype html>
    <html>
      <head>
        <LINK REL="CANONICAL" HREF="https://en.example.test/pricing/">
        <link rel="alternate" hreflang="en" href="https://en.example.test/pricing/" />
        <link rel="ALTERNATE nofollow" hreflang="de" href="https://de.example.test/preise/">
        <link rel="alternate" type="application/rss+xml" href="https://en.example.test/feed.xml">
        <template>
          <link rel="alternate" hreflang="fr" href="https://fr.example.test/">
        </template>
      </head>
      <body><h1>Pricing</h1></body>
    </html>
    """
    parsed = parse_html(html)
    assert parsed.canonical == "https://en.example.test/pricing/"
    assert parsed.hreflang_links == (
        HreflangLink(hreflang="en", href="https://en.example.test/pricing/", source="html"),
        HreflangLink(hreflang="de", href="https://de.example.test/preise/", source="html"),
    )


def test_parse_html_preserves_empty_hreflang_for_validation() -> None:
    html = '<head><link rel="alternate" hreflang="" href="https://en.example.test/"></head>'
    parsed = parse_html(html)
    assert parsed.hreflang_links == (
        HreflangLink(hreflang="", href="https://en.example.test/", source="html"),
    )


def test_parse_sitemap_urlset_with_xhtml_links() -> None:
    xml = """\ufeff<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
            xmlns:xhtml="http://www.w3.org/1999/xhtml">
      <url>
        <loc>https://en.example.test/</loc>
        <xhtml:link rel="alternate" hreflang="en" href="https://en.example.test/"/>
        <xhtml:link rel="alternate" hreflang="de" href="https://de.example.test/"/>
        <xhtml:link rel="alternate" hreflang="x-default" href="https://en.example.test/"/>
      </url>
    </urlset>
    """
    parsed = parse_sitemap(xml)
    assert parsed.kind == "urlset"
    assert len(parsed.urls) == 1
    entry = parsed.urls[0]
    assert entry.loc == "https://en.example.test/"
    assert entry.hreflang_links == (
        HreflangLink(hreflang="en", href="https://en.example.test/", source="sitemap"),
        HreflangLink(hreflang="de", href="https://de.example.test/", source="sitemap"),
        HreflangLink(hreflang="x-default", href="https://en.example.test/", source="sitemap"),
    )


def test_parse_sitemap_index() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://en.example.test/sitemap-1.xml</loc></sitemap>
      <sitemap><loc>https://de.example.test/sitemap-2.xml</loc></sitemap>
    </sitemapindex>
    """
    parsed = parse_sitemap(xml)
    assert parsed.kind == "sitemapindex"
    assert parsed.child_sitemaps == (
        "https://en.example.test/sitemap-1.xml",
        "https://de.example.test/sitemap-2.xml",
    )


@pytest.mark.parametrize(
    "bad_xml",
    [
        "",
        "<urlset><url></urlset>",
        "<html><body>not a sitemap</body></html>",
    ],
)
def test_parse_sitemap_rejects_invalid_inputs(bad_xml: str) -> None:
    with pytest.raises(SitemapParseError):
        parse_sitemap(bad_xml)
