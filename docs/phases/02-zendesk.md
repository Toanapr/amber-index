# Phase 02 · Collect Zendesk articles

[← Provider check](01-ai-check.md) · [All phases](../../PHASES.md) · [Next → Markdown](03-markdown.md)

**Planned time** · 00:30–01:15 · 45 minutes

**Verified on 19 Dec 2026.** Python and Docker collected 40 distinct
English articles, including the YouTube guide. The collection command
uses the public API and needs no Gemini key.

## Tasks

- [x] Set up Python 3.12 with `uv`, add [`.gitignore`](../../.gitignore)
      and [`.env.sample`](../../.env.sample), and verify the setup from a
      clean public clone of `main`.
- [x] Use `httpx` to call [Zendesk List Articles](https://developer.zendesk.com/api-reference/help_center/help-center-api/articles/)
      for each section below. Set timeouts and limit retries on 429 and 5xx
      responses.
- [x] Follow [cursor pagination](https://developer.zendesk.com/documentation/api-basics/pagination/paginating-through-lists-using-cursor-pagination/)
      through `meta.has_more` and `links.next`. Exercise multiple pages with
      `page[size]=2`.
- [x] Keep `id`, `title`, `body`, `html_url`, `updated_at` and `section_id`.
      Exclude drafts, empty bodies and other locales. Deduplicate by ID and
      report missing pages or sections.

## Source selection

```text
GET https://support.optisigns.com/api/v2/help_center/en-us/sections/{section_id}/articles.json?page[size]=100
```

| Section | Section ID | Articles observed on 19 Dec 2026 |
| --- | --- | ---: |
| [YouTube & Other Video Platforms](https://support.optisigns.com/hc/en-us/sections/26324076807315-Youtube-Other-Video-Platforms) | `26324076807315` | 9 |
| [Google Apps](https://support.optisigns.com/hc/en-us/sections/26324064516755-Google-Apps) | `26324064516755` | 12 |
| [Microsoft Apps](https://support.optisigns.com/hc/en-us/sections/26324023523603-Microsoft-Apps) | `26324023523603` | 14 |
| [Weather](https://support.optisigns.com/hc/en-us/sections/26323968117139-Weather) | `26323968117139` | 5 |

## Run the collector

From the repository root, run the default scan. To exercise pagination,
save a second scan in a separate directory and compare the two files.

```sh
uv sync --locked
ARTICLE_DIR=data/articles uv run python main.py --collect
ARTICLE_DIR=data/page2 uv run python main.py --collect --page-size 2
cmp data/articles/zendesk.json data/page2/zendesk.json
```

The [collector](../../src/scraper.py) reads the section IDs from
[configuration](../../src/config.py). It keeps the original HTML and
the newest eligible record per ID, then writes a UTF-8 JSON array sorted
by ID. Generated files stay under the ignored `data/` directory by default.
The command accepts page sizes from 1 to 100.

Requests use a 5-second connection timeout and a 15-second read timeout.
Each page gets up to three attempts for network failures, HTTP 429 or 5xx.
The default waits are one and two seconds. A numeric
[`Retry-After`](https://developer.zendesk.com/api-reference/introduction/rate-limits/)
overrides the wait. If the server requests more than 60 seconds, the run
stops and leaves the previous file intact.

Missing or repeated cursors, links outside the current section, malformed
records and sections without eligible articles stop the scan. The error
identifies the section and page. A failed scan or write exits with code 1
and preserves the last complete snapshot.

## Completion check

| Manual run | Page size | Pages | Unique articles | Filtered | Duplicates |
| --- | ---: | ---: | ---: | ---: | ---: |
| Python | 100 | 4 | 40 | 0 | 0 |
| Python | 2 | 21 | 40 | 0 | 0 |
| Docker | 100 | 4 | 40 | 0 | 0 |

All three runs produced identical bytes, including article `360051014713`.
The live source may change between runs. The collector requires **at least
30 distinct articles** and the YouTube guide before saving the snapshot.
The [offline tests](../../tests/test_scraper.py) cover pagination, retries,
filtering, deduplication, minimum counts and interrupted writes.
