"""Validation for hreflang tags (x-default and BCP 47 language/script/region tags).

Validates the subset of RFC 5646 / BCP 47 tags supported by search engines for hreflang:
``x-default``, ``language``, ``language-script``, ``language-region``, and
``language-script-region``.

Note on ``uk`` vs ``en-GB``:
- ``uk`` is the valid ISO 639-1 language code for Ukrainian (e.g. ``uk``, ``uk-UA``).
- ``UK`` is *not* a valid ISO 3166-1 region code; United Kingdom uses ``GB`` (e.g. ``en-GB``).
"""

from __future__ import annotations

from dataclasses import dataclass


def _code_set(raw: str) -> frozenset[str]:
    return frozenset(raw.split())


# All 184 ISO 639-1 two-letter language codes.
ISO_639_1_CODES: frozenset[str] = _code_set(
    "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu "
    "cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi "
    "ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks "
    "ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl "
    "nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl "
    "sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve "
    "vi vo wa wo xh yi yo za zh zu"
)

# Common ISO 639-2 / 639-3 three-letter language codes that do not have an ISO 639-1 equivalent.
ISO_639_3_WEB_CODES: frozenset[str] = _code_set(
    "ast bar bho ceb ckb cmn dsb fil fur gsw haw hmn hsb ilo kab kok ksh lmo mai mni mul nan "
    "nap nds new nso pap pms sat scn sco szl tpi und vec war wuu yue zgh zxx"
)

# ISO 639-2/3 codes that must use their shorter ISO 639-1 equivalent per RFC 5646 section 2.2.1.
THREE_TO_TWO_LETTER: dict[str, str] = {
    "ara": "ar",
    "bul": "bg",
    "cat": "ca",
    "ces": "cs",
    "chi": "zh",
    "cze": "cs",
    "dan": "da",
    "deu": "de",
    "dut": "nl",
    "ell": "el",
    "eng": "en",
    "est": "et",
    "fin": "fi",
    "fra": "fr",
    "fre": "fr",
    "ger": "de",
    "gre": "el",
    "heb": "he",
    "hin": "hi",
    "hrv": "hr",
    "hun": "hu",
    "ind": "id",
    "ita": "it",
    "jpn": "ja",
    "kor": "ko",
    "lav": "lv",
    "lit": "lt",
    "may": "ms",
    "msa": "ms",
    "nld": "nl",
    "nor": "no",
    "pol": "pl",
    "por": "pt",
    "ron": "ro",
    "rum": "ro",
    "rus": "ru",
    "slk": "sk",
    "slo": "sk",
    "slv": "sl",
    "spa": "es",
    "swe": "sv",
    "tha": "th",
    "tur": "tr",
    "ukr": "uk",
    "vie": "vi",
    "zho": "zh",
}

# Deprecated ISO 639-1 codes with their modern replacements.
DEPRECATED_LANGUAGE_CODES: dict[str, str] = {
    "in": "id",
    "iw": "he",
    "ji": "yi",
    "mo": "ro",
}

# Common mistakes where a country code is mistakenly used in the language position.
COUNTRY_AS_LANGUAGE_HINTS: dict[str, str] = {
    "at": "de-AT",
    "au": "en-AU",
    "cn": "zh' or 'zh-Hans-CN",
    "cz": "cs' or 'cs-CZ",
    "dk": "da' or 'da-DK",
    "gb": "en-GB",
    "gr": "el' or 'el-GR",
    "hk": "zh-Hant-HK' or 'zh-HK",
    "il": "he' or 'he-IL",
    "jp": "ja' or 'ja-JP",
    "mx": "es-MX",
    "nz": "en-NZ",
    "ua": "uk' or 'uk-UA",
    "us": "en-US",
}

# Common ISO 15924 four-letter script codes used in BCP 47 language tags.
ISO_15924_SCRIPTS: frozenset[str] = _code_set(
    "Adlm Arab Armn Beng Bopo Cans Cher Cyrl Deva Ethi Geor Grek Gujr Guru Hang Hani Hans "
    "Hant Hebr Hira Jpan Kana Khmr Knda Kore Laoo Latn Mlym Mong Mymr Nkoo Orya Sinh Syrc "
    "Taml Telu Tfng Thaa Thai Tibt Vaii Yiii"
)

# All 249 officially assigned ISO 3166-1 alpha-2 country codes plus XK (Kosovo, CLDR/BCP 47).
ISO_3166_1_REGIONS: frozenset[str] = _code_set(
    "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO "
    "BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ "
    "DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP "
    "GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG "
    "KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML "
    "MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE "
    "PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL "
    "SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM "
    "US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW"
)

# Standard UN M.49 three-digit macro-region codes valid in BCP 47 (e.g. es-419).
UN_M49_REGIONS: frozenset[str] = _code_set(
    "001 002 003 005 009 011 013 014 015 017 018 019 021 029 030 034 035 039 053 054 057 061 "
    "142 143 145 150 151 154 155 202 419"
)


@dataclass(frozen=True)
class TagValidationResult:
    """Result of validating a single hreflang attribute value."""

    is_valid: bool
    normalized: str
    error: str | None = None


def normalize_hreflang(tag: str) -> str:
    """Return a canonicalized representation of a syntactically valid hreflang tag."""
    cleaned = tag.strip()
    if cleaned.lower() == "x-default":
        return "x-default"
    parts = cleaned.split("-")
    normalized: list[str] = []
    for index, part in enumerate(parts):
        if index == 0:
            normalized.append(part.lower())
        elif len(part) == 4 and part.isalpha():
            normalized.append(part.title())
        elif (len(part) == 2 and part.isalpha()) or (len(part) == 3 and part.isdigit()):
            normalized.append(part.upper())
        else:
            normalized.append(part.lower())
    return "-".join(normalized)


def _validate_language(lang: str) -> str | None:
    """Return an error message if ``lang`` is not a valid BCP 47 primary language subtag."""
    if not lang.isascii() or not lang.isalpha():
        return f"Invalid language subtag '{lang}'; expected 2-letter ISO 639-1 code."

    lower = lang.lower()
    if lower in COUNTRY_AS_LANGUAGE_HINTS:
        suggestion = COUNTRY_AS_LANGUAGE_HINTS[lower]
        return (
            f"Language subtag '{lang}' is a country code, not an ISO 639 language code; "
            f"use '{suggestion}'."
        )
    if lower in DEPRECATED_LANGUAGE_CODES:
        replacement = DEPRECATED_LANGUAGE_CODES[lower]
        return f"Language subtag '{lang}' is deprecated in BCP 47; use '{replacement}' instead."
    if len(lower) == 2:
        if lower in ISO_639_1_CODES:
            return None
        return f"Unknown ISO 639-1 language subtag '{lang}'."
    if len(lower) == 3:
        if lower in THREE_TO_TWO_LETTER:
            short = THREE_TO_TWO_LETTER[lower]
            return f"Use the 2-letter ISO 639-1 code '{short}' instead of 3-letter '{lang}'."
        if lower in ISO_639_3_WEB_CODES:
            return None
        return f"Unknown 3-letter ISO 639 language subtag '{lang}'."
    return (
        f"Invalid language subtag '{lang}'; expected a 2-letter ISO 639-1 "
        "(or supported 3-letter ISO 639-3) code."
    )


def _validate_script(script: str) -> str | None:
    """Return an error message if ``script`` is not a known ISO 15924 script subtag."""
    titled = script.title()
    if titled in ISO_15924_SCRIPTS:
        return None
    return f"Unknown ISO 15924 script subtag '{script}'."


def _validate_region(region: str, lang_lower: str) -> str | None:
    """Return an error message if ``region`` is not a valid ISO 3166-1 or UN M.49 region."""
    upper = region.upper()
    if upper == "UK":
        return (
            f"Region subtag '{region}' is not a valid ISO 3166-1 code; "
            f"use 'GB' for the United Kingdom (e.g. '{lang_lower}-GB')."
        )
    if len(upper) == 2 and upper.isascii() and upper.isalpha():
        if upper in ISO_3166_1_REGIONS:
            return None
        return f"Unknown ISO 3166-1 region subtag '{region}'."
    if len(upper) == 3 and upper.isascii() and upper.isdigit():
        if upper in UN_M49_REGIONS:
            return None
        return f"Unknown UN M.49 numeric region subtag '{region}'."
    return f"Invalid region subtag '{region}'; expected 2-letter ISO 3166-1 or 3-digit UN M.49."


def validate_hreflang(tag: str) -> TagValidationResult:
    """Validate an hreflang attribute value against x-default and BCP 47 rules."""
    cleaned = tag.strip()
    if not cleaned:
        return TagValidationResult(
            is_valid=False,
            normalized="",
            error="Empty hreflang value; expected a BCP 47 language tag or 'x-default'.",
        )

    if any(ch.isspace() for ch in cleaned):
        return TagValidationResult(
            is_valid=False,
            normalized=cleaned.lower(),
            error=f"Invalid whitespace inside hreflang tag '{cleaned}'.",
        )

    if "_" in cleaned:
        suggested = normalize_hreflang(cleaned.replace("_", "-"))
        return TagValidationResult(
            is_valid=False,
            normalized=cleaned.lower(),
            error=(
                f"Invalid separator '_' in '{cleaned}'; BCP 47 tags must use hyphens '-' "
                f"(e.g. '{suggested}')."
            ),
        )

    if cleaned.lower() == "x-default":
        return TagValidationResult(is_valid=True, normalized="x-default")

    parts = cleaned.split("-")
    if any(part == "" for part in parts):
        return TagValidationResult(
            is_valid=False,
            normalized=cleaned.lower(),
            error=f"Malformed hreflang tag '{cleaned}' contains an empty subtag.",
        )

    lang = parts[0]
    lang_error = _validate_language(lang)
    if lang_error is not None:
        return TagValidationResult(is_valid=False, normalized=cleaned.lower(), error=lang_error)

    lang_lower = lang.lower()
    if len(parts) == 1:
        return TagValidationResult(is_valid=True, normalized=lang_lower)

    if len(parts) == 2:
        second = parts[1]
        if len(second) == 4 and second.isascii() and second.isalpha():
            script_error = _validate_script(second)
            if script_error is not None:
                return TagValidationResult(
                    is_valid=False, normalized=cleaned.lower(), error=script_error
                )
            return TagValidationResult(is_valid=True, normalized=f"{lang_lower}-{second.title()}")

        region_error = _validate_region(second, lang_lower)
        if region_error is not None:
            return TagValidationResult(
                is_valid=False, normalized=cleaned.lower(), error=region_error
            )
        return TagValidationResult(is_valid=True, normalized=f"{lang_lower}-{second.upper()}")

    if len(parts) == 3:
        second, third = parts[1], parts[2]
        if (len(second) == 2 and second.isalpha()) and (len(third) == 4 and third.isalpha()):
            return TagValidationResult(
                is_valid=False,
                normalized=cleaned.lower(),
                error=(
                    f"Invalid subtag order in '{cleaned}'; script must precede region "
                    f"(e.g. '{lang_lower}-{third.title()}-{second.upper()}')."
                ),
            )
        if not (len(second) == 4 and second.isascii() and second.isalpha()):
            return TagValidationResult(
                is_valid=False,
                normalized=cleaned.lower(),
                error=(
                    f"Invalid script subtag '{second}' in '{cleaned}'; "
                    "expected a 4-letter ISO 15924 script code before the region."
                ),
            )
        script_error = _validate_script(second)
        if script_error is not None:
            return TagValidationResult(
                is_valid=False, normalized=cleaned.lower(), error=script_error
            )
        region_error = _validate_region(third, lang_lower)
        if region_error is not None:
            return TagValidationResult(
                is_valid=False, normalized=cleaned.lower(), error=region_error
            )
        return TagValidationResult(
            is_valid=True,
            normalized=f"{lang_lower}-{second.title()}-{third.upper()}",
        )

    return TagValidationResult(
        is_valid=False,
        normalized=cleaned.lower(),
        error=(
            f"Unsupported hreflang tag '{cleaned}'; expected language, language-region, "
            "language-script, or language-script-region."
        ),
    )
