# hreflang-check

[![CI](https://github.com/pmultkor/hreflang-check/actions/workflows/ci.yml/badge.svg)](https://github.com/pmultkor/hreflang-check/actions/workflows/ci.yml)

Zero-dependency Python CLI and GitHub Action that validates `hreflang` annotations across single-domain and cross-domain websites.

It checks the full `hreflang` graph — return links, self-references, canonical alignment, BCP 47 language/script/region tags, duplicate codes, relative URLs, and target HTTP status codes — using only the Python 3.10+ standard library.

## Why cross-domain checks matter

Multi-domain setups (for example `en.example.test` paired with `de.example.test`) frequently drift out of sync: one site adds a page or changes a slug while the sibling domain never adds the return link, or points to a non-canonical URL. `hreflang-check` lets you pass multiple `--site ORIGIN=DIR` build directories in CI (or fetch live sitemaps/URLs) and validates reciprocity across all domains together.

## Installation

Requires Python 3.10 or newer. No runtime dependencies are installed.

```bash
pip install hreflang-check
```

Or run directly from a checkout without installing anything:

```bash
PYTHONPATH=src python -m hreflang_check --help
```

**No install?** Check one page in the browser: the free [hreflang checker](https://getseodoc.com/en/hreflang-checker) opens up to 40 language versions of a page and shows which ones do not link back. Use this CLI for whole sites and CI.

## CLI usage

### Static build directories (same-domain or cross-domain)

Pass `--site ORIGIN=DIR` once per domain. `index.html` files map to `/` and `/<dir>/`; other `.html` / `.htm` files keep their relative paths.

```bash
hreflang-check \
  --site https://en.example.test=./examples/valid/en \
  --site https://de.example.test=./examples/valid/de
```

### Live XML sitemaps and URLs

Check a live sitemap (including `<sitemapindex>` files and `<xhtml:link>` annotations) or individual page URLs. Discovered `hreflang` targets — including cross-domain counterparts — are fetched automatically up to `--max-pages`.

```bash
hreflang-check --sitemap https://en.example.test/sitemap.xml --max-pages 200
```

```bash
hreflang-check \
  --url https://en.example.test/ \
  --url https://en.example.test/pricing/ \
  --timeout 10 \
  --workers 5
```

### Common flags

- `--format text|json` — human-readable report (default) or machine-readable JSON.
- `--fail-on error|warning|never` — exit code threshold (default: `error`).
- `--max-pages N` — cap total fetched pages in live mode (default: `100`).
- `--timeout SECONDS` — per-request HTTP timeout in live mode (default: `10.0`).
- `--workers N` — concurrent HTTP worker threads in live mode (default: `5`).

Exit codes: `0` (pass), `1` (findings at or above `--fail-on`), `2` (invalid arguments, unreadable directory/sitemap, or invalid URL scheme).

## Example output

Running against the bundled broken cross-domain example (`examples/broken-cross-domain/`):

```bash
hreflang-check \
  --site https://en.example.test=./examples/broken-cross-domain/en \
  --site https://de.example.test=./examples/broken-cross-domain/de
```

```text
hreflang-check summary
----------------------
Pages checked : 4
Errors        : 4
Warnings      : 1

Findings
--------
[ERROR] canonical_mismatch
  Page   : https://de.example.test/preise/
  Target : https://de.example.test/
  Detail : Page declares canonical https://de.example.test/ instead of itself (https://de.example.test/preise/) while declaring hreflang links.

[ERROR] invalid_hreflang
  Page   : https://en.example.test/
  Tag    : en-UK -> https://en.example.test/
  Detail : Region subtag 'UK' is not a valid ISO 3166-1 code; use 'GB' for the United Kingdom (e.g. 'en-GB').

[ERROR] canonical_mismatch
  Page   : https://en.example.test/pricing/
  Tag    : de -> https://de.example.test/preise/
  Detail : Target page https://de.example.test/preise/ declares canonical https://de.example.test/ instead of https://de.example.test/preise/.

[ERROR] missing_return_link
  Page   : https://en.example.test/pricing/
  Tag    : de -> https://de.example.test/preise/
  Detail : Target page https://de.example.test/preise/ does not link back to https://en.example.test/pricing/.

[WARNING] missing_x_default
  Page   : https://de.example.test/preise/
  Detail : Page declares hreflang annotations without an 'x-default' fallback.

Summary by check
----------------
  canonical_mismatch   2 error(s)
  invalid_hreflang     1 error(s)
  missing_return_link  1 error(s)
  missing_x_default    1 warning(s)
```

## GitHub Action

The repository ships a composite GitHub Action (`action.yml`) that runs `python -m hreflang_check` directly from the action source with zero `pip install` overhead.

```yaml
name: Validate hreflang

on:
  pull_request:

jobs:
  hreflang:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Check cross-domain static build
        id: hreflang
        uses: pmultkor/hreflang-check@v0.1.1
        with:
          sites: |
            https://en.example.test=./dist/en
            https://de.example.test=./dist/de
          fail-on: error

      - name: Print counts
        if: always()
        run: |
          echo "Pages: ${{ steps.hreflang.outputs.pages-checked }}"
          echo "Errors: ${{ steps.hreflang.outputs.errors }}"
          echo "Warnings: ${{ steps.hreflang.outputs.warnings }}"
```

Live sitemap check on a schedule:

```yaml
      - uses: pmultkor/hreflang-check@v0.1.1
        with:
          sitemap: https://en.example.test/sitemap.xml
          max-pages: "200"
          format: text
```

### Action inputs and outputs

| Input | Default | Description |
| --- | --- | --- |
| `sites` | `""` | Multiline `ORIGIN=DIR` static site mappings |
| `sitemap` | `""` | Multiline XML sitemap or sitemap index URLs |
| `urls` | `""` | Multiline live page URLs |
| `format` | `text` | Output format (`text` or `json`) |
| `fail-on` | `error` | Fail threshold (`error`, `warning`, or `never`) |
| `max-pages` | `100` | Maximum live pages to fetch |
| `python-version` | `3.12` | Python version (`>= 3.10`) |

Outputs: `errors`, `warnings`, `pages-checked`.

## Checks performed

| Code | Severity | What it checks |
| --- | --- | --- |
| `missing_return_link` | `error` | Page A declares an `hreflang` link to page B (same-domain or cross-domain), but B does not link back to A. |
| `missing_self_link` | `error` | Page declares `hreflang` links without including a self-referencing link to its own URL. |
| `canonical_mismatch` | `error` | Page declares a non-self `<link rel="canonical">` while participating in `hreflang`, or targets a page whose canonical points elsewhere. |
| `duplicate_hreflang` | `error` | The same normalized `hreflang` code appears on a page pointing to two or more different URLs. |
| `relative_url` | `error` | An `hreflang` `href` value is relative or missing an `http://` / `https://` scheme. |
| `invalid_hreflang` | `error` | Invalid `hreflang` value: underscores (`en_US`), invalid region `UK` instead of `GB` (`en-UK`), country codes used as languages (`jp`, `gb`, `cn`, `dk`), deprecated codes (`iw`, `in`), 3-letter codes with 2-letter equivalents (`eng`), wrong subtag order (`zh-CN-Hans`), or unknown ISO 639 / ISO 15924 / ISO 3166-1 / UN M.49 subtags. Note that standalone `uk` is valid ISO 639-1 for Ukrainian. |
| `unreachable_target` | `error` | Target URL returned a non-200 HTTP status, redirected (3xx), failed to connect, or is missing from a loaded static `--site` origin. |
| `missing_x_default` | `warning` | Page declares `hreflang` links without an `x-default` fallback entry. |

## Bundled examples

All example domains use the reserved `.test` TLD (RFC 2606) and contain synthetic HTML:

- [`examples/valid/`][valid] — two synthetic cross-domain sites (`en.example.test` and `de.example.test`) with complete reciprocal links, self-links, `x-default`, and self-canonicals (`0` errors, `0` warnings).
- [`examples/broken-cross-domain/`][broken-cross-domain] — the same two domains with an invalid `en-UK` tag, a one-way cross-domain link, a canonical mismatch, and a missing `x-default` fallback.

To check a single URL in the browser without installing anything, use the [SEOdoc hreflang checker][hreflang-checker].

## What this does not check

- **HTTP `Link` response headers:** only HTML `<link rel="alternate" hreflang="...">` and XML sitemap `<xhtml:link>` annotations are parsed.
- **Client-side JavaScript rendering:** live mode fetches raw HTML via `urllib.request` without executing JavaScript.
- **Indexability signals:** `robots.txt`, `meta name="robots" content="noindex"`, and `X-Robots-Tag` headers are not evaluated.
- **Content language or translation quality:** the checker verifies link structure and tag syntax, not whether a page's visible text matches its declared language.

## Development

```bash
pip install -e ".[dev]"
pytest -v
ruff check .
ruff format --check .
mypy --strict src
```

## License

[MIT][license]. Published by [SEOdoc][getseodoc].

[valid]: https://github.com/pmultkor/hreflang-check/tree/main/examples/valid/
[broken-cross-domain]: https://github.com/pmultkor/hreflang-check/tree/main/examples/broken-cross-domain/
[hreflang-checker]: https://getseodoc.com/en/hreflang-checker
[license]: https://github.com/pmultkor/hreflang-check/blob/main/LICENSE
[getseodoc]: https://getseodoc.com/
