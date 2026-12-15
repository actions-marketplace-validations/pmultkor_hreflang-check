"""Tests for the core hreflang graph validator."""

from __future__ import annotations

from hreflang_check.checker import check_pages, normalize_url
from hreflang_check.models import HreflangLink, IssueCode, PageData


def test_normalize_url_rules() -> None:
    assert normalize_url("HTTPS://Example.TEST:443") == "https://example.test/"
    assert normalize_url("http://Example.TEST:80/a?x=1#frag") == "http://example.test/a?x=1"
    assert normalize_url("https://example.test:8443/a/") == "https://example.test:8443/a/"
    assert normalize_url("https://example.test/a") != normalize_url("https://example.test/a/")


def test_valid_cross_domain_cluster_passes() -> None:
    pages = [
        PageData(
            url="https://en.example.test/pricing/",
            canonical="https://en.example.test/pricing/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/pricing/"),
                HreflangLink("de", "https://de.example.test/preise/"),
                HreflangLink("x-default", "https://en.example.test/pricing/"),
            ),
        ),
        PageData(
            url="https://de.example.test/preise/",
            canonical="https://de.example.test/preise/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/preise/"),
                HreflangLink("en", "https://en.example.test/pricing/"),
                HreflangLink("x-default", "https://en.example.test/pricing/"),
            ),
        ),
    ]
    report = check_pages(pages)
    assert report.pages_checked == 2
    assert report.error_count == 0
    assert report.warning_count == 0
    assert report.issues == ()


def test_monolingual_page_without_hreflang_has_no_issues() -> None:
    pages = [PageData(url="https://en.example.test/imprint/", canonical="/imprint/")]
    report = check_pages(pages)
    assert report.error_count == 0
    assert report.warning_count == 0


def test_missing_return_link_cross_domain() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            canonical="https://en.example.test/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("de", "https://de.example.test/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        ),
        PageData(
            url="https://de.example.test/",
            canonical="https://de.example.test/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/"),
                HreflangLink("x-default", "https://de.example.test/"),
            ),
        ),
    ]
    report = check_pages(pages)
    codes = [issue.code for issue in report.issues]
    assert codes == [IssueCode.MISSING_RETURN_LINK]
    assert report.issues[0].url == "https://en.example.test/"
    assert report.issues[0].target_url == "https://de.example.test/"


def test_missing_self_link() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/"),
                HreflangLink("x-default", "https://de.example.test/"),
            ),
        ),
        PageData(
            url="https://de.example.test/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/"),
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("x-default", "https://de.example.test/"),
            ),
        ),
    ]
    report = check_pages(pages)
    assert [issue.code for issue in report.issues] == [IssueCode.MISSING_SELF_LINK]
    assert report.issues[0].url == "https://en.example.test/"


def test_canonical_mismatch_target_and_self() -> None:
    pages = [
        PageData(
            url="https://en.example.test/pricing/",
            canonical="https://en.example.test/pricing/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/pricing/"),
                HreflangLink("de", "https://de.example.test/preise/"),
                HreflangLink("x-default", "https://en.example.test/pricing/"),
            ),
        ),
        PageData(
            url="https://de.example.test/preise/",
            canonical="https://de.example.test/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/preise/"),
                HreflangLink("en", "https://en.example.test/pricing/"),
                HreflangLink("x-default", "https://en.example.test/pricing/"),
            ),
        ),
    ]
    report = check_pages(pages)
    assert report.error_count == 2
    assert all(issue.code == IssueCode.CANONICAL_MISMATCH for issue in report.issues)
    assert {issue.url for issue in report.issues} == {
        "https://en.example.test/pricing/",
        "https://de.example.test/preise/",
    }


def test_relative_canonical_matching_page_is_accepted() -> None:
    pages = [
        PageData(
            url="https://en.example.test/pricing/",
            canonical="/pricing/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/pricing/"),
                HreflangLink("x-default", "https://en.example.test/pricing/"),
            ),
        )
    ]
    report = check_pages(pages)
    assert report.error_count == 0


def test_duplicate_hreflang_pointing_to_different_urls() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("de", "https://de.example.test/a/"),
                HreflangLink("DE", "https://de.example.test/b/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        ),
        PageData(
            url="https://de.example.test/a/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/a/"),
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        ),
        PageData(
            url="https://de.example.test/b/",
            hreflang_links=(
                HreflangLink("de", "https://de.example.test/b/"),
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        ),
    ]
    report = check_pages(pages)
    assert [issue.code for issue in report.issues] == [IssueCode.DUPLICATE_HREFLANG]
    assert report.issues[0].hreflang == "de"


def test_relative_hreflang_url_is_flagged() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("de", "/de/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        )
    ]
    report = check_pages(pages)
    assert [issue.code for issue in report.issues] == [IssueCode.RELATIVE_URL]
    assert report.issues[0].target_url == "/de/"


def test_invalid_hreflang_tag_is_flagged() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(
                HreflangLink("en_US", "https://en.example.test/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        )
    ]
    report = check_pages(pages)
    assert [issue.code for issue in report.issues] == [IssueCode.INVALID_HREFLANG]


def test_unreachable_and_redirected_targets() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("de", "https://de.example.test/missing/"),
                HreflangLink("fr", "https://fr.example.test/old/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        ),
        PageData(url="https://de.example.test/missing/", status_code=404),
        PageData(
            url="https://fr.example.test/old/",
            status_code=301,
            redirect_to="https://fr.example.test/new/",
        ),
    ]
    report = check_pages(pages)
    assert report.error_count == 2
    assert all(issue.code == IssueCode.UNREACHABLE_TARGET for issue in report.issues)
    assert any("HTTP 404" in issue.message for issue in report.issues)
    assert any("redirected (HTTP 301)" in issue.message for issue in report.issues)


def test_missing_x_default_is_warning_only() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(HreflangLink("en", "https://en.example.test/"),),
        )
    ]
    report = check_pages(pages)
    assert report.error_count == 0
    assert report.warning_count == 1
    assert report.issues[0].code == IssueCode.MISSING_X_DEFAULT
    assert report.issues[0].severity == "warning"
    assert report.should_fail("error") is False
    assert report.should_fail("warning") is True
    assert report.should_fail("never") is False


def test_known_origins_and_skipped_targets() -> None:
    pages = [
        PageData(
            url="https://en.example.test/",
            hreflang_links=(
                HreflangLink("en", "https://en.example.test/"),
                HreflangLink("en-GB", "https://en.example.test/missing/"),
                HreflangLink("de", "https://de.example.test/"),
                HreflangLink("fr", "https://fr.example.test/"),
                HreflangLink("x-default", "https://en.example.test/"),
            ),
        )
    ]
    report = check_pages(
        pages,
        known_origins={"https://en.example.test"},
        skipped_urls={"https://fr.example.test/"},
    )
    assert report.skipped_targets == 1
    by_target = {issue.target_url: issue.code for issue in report.issues}
    assert by_target == {
        "https://en.example.test/missing/": IssueCode.UNREACHABLE_TARGET,
        "https://de.example.test/": IssueCode.MISSING_RETURN_LINK,
    }
