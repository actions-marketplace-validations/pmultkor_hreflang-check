"""HTML and XML sitemap parsers for hreflang and canonical extraction."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal

from hreflang_check.models import HreflangLink

_XHTML_NAMESPACES: frozenset[str] = frozenset(
    {
        "",
        "http://www.w3.org/1999/xhtml",
        "https://www.w3.org/1999/xhtml",
    }
)


class SitemapParseError(ValueError):
    """Raised when an XML sitemap cannot be parsed or has an unexpected root element."""


@dataclass(frozen=True)
class ParsedHtml:
    """Extracted hreflang links and canonical URL from an HTML document."""

    hreflang_links: tuple[HreflangLink, ...]
    canonical: str | None = None


@dataclass(frozen=True)
class SitemapUrlEntry:
    """A single ``<url>`` entry from a sitemap ``<urlset>``."""

    loc: str
    hreflang_links: tuple[HreflangLink, ...] = ()


@dataclass(frozen=True)
class ParsedSitemap:
    """Parsed XML sitemap (either a ``urlset`` or a ``sitemapindex``)."""

    kind: Literal["urlset", "sitemapindex"]
    urls: tuple[SitemapUrlEntry, ...] = ()
    child_sitemaps: tuple[str, ...] = ()


class _HtmlLinkParser(HTMLParser):
    """Lightweight stdlib HTML parser extracting canonical and hreflang ``<link>`` tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hreflang_links: list[HreflangLink] = []
        self.canonical: str | None = None
        self._template_depth: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "template":
            self._template_depth += 1
            return
        if self._template_depth > 0 or tag != "link":
            return

        attr_map: dict[str, str] = {}
        for name, value in attrs:
            if name not in attr_map:
                attr_map[name] = value if value is not None else ""

        rel_raw = attr_map.get("rel", "")
        if not rel_raw:
            return
        rel_tokens = set(rel_raw.lower().split())

        if "alternate" in rel_tokens and "hreflang" in attr_map:
            self.hreflang_links.append(
                HreflangLink(
                    hreflang=attr_map["hreflang"].strip(),
                    href=attr_map.get("href", "").strip(),
                    source="html",
                )
            )

        if "canonical" in rel_tokens and self.canonical is None:
            href = attr_map.get("href", "").strip()
            if href:
                self.canonical = href

    def handle_endtag(self, tag: str) -> None:
        if tag == "template" and self._template_depth > 0:
            self._template_depth -= 1


def parse_html(html: str) -> ParsedHtml:
    """Parse ``<link rel="alternate" hreflang=...>`` and ``<link rel="canonical">`` from HTML."""
    parser = _HtmlLinkParser()
    parser.feed(html)
    parser.close()
    return ParsedHtml(
        hreflang_links=tuple(parser.hreflang_links),
        canonical=parser.canonical,
    )


def _split_tag(tag: str) -> tuple[str, str]:
    """Split an ElementTree Clark-notation tag into ``(namespace, local_name)``."""
    if tag.startswith("{") and "}" in tag:
        ns, local = tag[1:].split("}", 1)
        return ns, local
    return "", tag


def parse_sitemap(xml_text: str) -> ParsedSitemap:
    """Parse an XML sitemap (``<urlset>``) or sitemap index (``<sitemapindex>``)."""
    cleaned = xml_text.lstrip("\ufeff \t\r\n")
    if not cleaned:
        raise SitemapParseError("Sitemap XML is empty.")

    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise SitemapParseError(f"Invalid sitemap XML: {exc}") from exc

    _, root_name = _split_tag(root.tag)

    if root_name == "sitemapindex":
        children: list[str] = []
        for elem in root:
            _, child_name = _split_tag(elem.tag)
            if child_name != "sitemap":
                continue
            for sub in elem:
                _, sub_name = _split_tag(sub.tag)
                if sub_name == "loc" and sub.text and sub.text.strip():
                    children.append(sub.text.strip())
                    break
        return ParsedSitemap(kind="sitemapindex", child_sitemaps=tuple(children))

    if root_name == "urlset":
        entries: list[SitemapUrlEntry] = []
        for elem in root:
            _, child_name = _split_tag(elem.tag)
            if child_name != "url":
                continue
            loc = ""
            links: list[HreflangLink] = []
            for sub in elem:
                sub_ns, sub_name = _split_tag(sub.tag)
                if sub_name == "loc" and sub.text and not loc:
                    loc = sub.text.strip()
                elif sub_name == "link" and sub_ns in _XHTML_NAMESPACES:
                    rel_raw = sub.attrib.get("rel", "")
                    rel_tokens = set(rel_raw.lower().split())
                    if "alternate" in rel_tokens and "hreflang" in sub.attrib:
                        links.append(
                            HreflangLink(
                                hreflang=sub.attrib["hreflang"].strip(),
                                href=sub.attrib.get("href", "").strip(),
                                source="sitemap",
                            )
                        )
            if loc:
                entries.append(SitemapUrlEntry(loc=loc, hreflang_links=tuple(links)))
        return ParsedSitemap(kind="urlset", urls=tuple(entries))

    raise SitemapParseError(
        f"Unexpected sitemap root element <{root_name}>; expected <urlset> or <sitemapindex>."
    )
