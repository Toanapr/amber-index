# Phase 02 · Collect Zendesk articles

[← Provider check](01-ai-check.md) · [All phases](../../PHASES.md) · [Next → Markdown](03-markdown.md)

**Planned time** · 00:30–01:15 · 45 minutes

Build a reliable set of public English articles for conversion. This phase
can proceed while access to the AI provider is pending.

## Tasks

- [x] Set up Python 3.12 with `uv`, add [`.gitignore`](../../.gitignore)
      and [`.env.sample`](../../.env.sample), and verify the setup from a
      clean public clone of `main`.
- [ ] Use `httpx` to call [Zendesk List Articles](https://developer.zendesk.com/api-reference/help_center/help-center-api/articles/)
      for each section below. Set timeouts and limit retries on 429 and 5xx
      responses.
- [ ] Follow [cursor pagination](https://developer.zendesk.com/documentation/api-basics/pagination/paginating-through-lists-using-cursor-pagination/)
      through `meta.has_more` and `links.next`. Exercise multiple pages with
      `page[size]=2`.
- [ ] Keep `id`, `title`, `body`, `html_url`, `updated_at` and `section_id`.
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

## Completion check

Page sizes 2 and 100 must yield the same IDs for an unchanged source.
Require **at least 30 eligible articles**, including YouTube article
`360051014713`. The observed total of 40 can change as the source evolves.

**Outputs** · `pyproject.toml`, `uv.lock`, `src/config.py`, `src/scraper.py`
and a deduplicated set of article records with HTML bodies for Phase 03.
