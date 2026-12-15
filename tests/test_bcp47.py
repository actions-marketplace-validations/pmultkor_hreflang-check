"""Tests for BCP 47 and x-default hreflang tag validation."""

from __future__ import annotations

import pytest

from hreflang_check.bcp47 import normalize_hreflang, validate_hreflang


@pytest.mark.parametrize(
    ("tag", "expected_normalized"),
    [
        ("x-default", "x-default"),
        ("X-DEFAULT", "x-default"),
        ("en", "en"),
        ("DE", "de"),
        ("uk", "uk"),
        ("uk-UA", "uk-UA"),
        ("en-GB", "en-GB"),
        ("en-gb", "en-GB"),
        ("de-CH", "de-CH"),
        ("es-419", "es-419"),
        ("zh-Hans", "zh-Hans"),
        ("zh-hans-cn", "zh-Hans-CN"),
        ("zh-Hant-TW", "zh-Hant-TW"),
        ("sr-Latn-RS", "sr-Latn-RS"),
        ("fil", "fil"),
        ("gsw-CH", "gsw-CH"),
    ],
)
def test_valid_hreflang_tags(tag: str, expected_normalized: str) -> None:
    result = validate_hreflang(tag)
    assert result.is_valid is True
    assert result.error is None
    assert result.normalized == expected_normalized


@pytest.mark.parametrize(
    ("tag", "expected_fragment"),
    [
        ("", "Empty"),
        ("   ", "Empty"),
        ("en US", "whitespace"),
        ("en_US", "hyphen"),
        ("zh_Hans_CN", "hyphen"),
        ("en-UK", "GB"),
        ("uk-UK", "GB"),
        ("jp", "ja"),
        ("jp-JP", "ja"),
        ("gb", "en-GB"),
        ("us", "en-US"),
        ("cn", "zh"),
        ("dk", "da"),
        ("iw", "he"),
        ("in", "id"),
        ("eng", "en"),
        ("deu-AT", "de"),
        ("zz", "Unknown ISO 639-1"),
        ("xyz", "Unknown 3-letter"),
        ("en-ZZ", "Unknown ISO 3166-1"),
        ("es-999", "Unknown UN M.49"),
        ("zh-Xxxx-CN", "Unknown ISO 15924"),
        ("zh-CN-Hans", "script must precede region"),
        ("en-", "empty subtag"),
        ("en--US", "empty subtag"),
        ("en-Latn-US-extra", "Unsupported"),
    ],
)
def test_invalid_hreflang_tags(tag: str, expected_fragment: str) -> None:
    result = validate_hreflang(tag)
    assert result.is_valid is False
    assert result.error is not None
    assert expected_fragment in result.error


def test_normalize_hreflang_casing() -> None:
    assert normalize_hreflang("  ZH-hans-cn  ") == "zh-Hans-CN"
    assert normalize_hreflang("X-Default") == "x-default"
