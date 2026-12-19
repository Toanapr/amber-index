# Phase 07 · Test the pipeline

[← Deployment](06-deployment.md) · [All phases](../../PHASES.md) · [Next → Final review](08-submission.md)

**Planned time** · 05:30–06:30 · 60 minutes

Test the failure modes that could lose instructions, break citations or
upload duplicate documents. Extend the [existing setup tests](../../tests/test_setup.py)
with `pytest`, `respx` and a fake implementation of the store client.

## Tasks

- [ ] Reuse the HTML fixtures from Phase 03. Add two pages of sample
      Zendesk records and representative file states for the store.
- [ ] Cover Markdown conversion and synchronization first, then the other
      cases below. Assert both the number of upload calls and the article
      IDs sent.
- [ ] Run the test and style checks below. Fix failures and rerun the
      complete suite.

| Area | Scenario | Expected behavior |
| --- | --- | --- |
| Markdown | Navigation, scripts, a TIP table, relative links, headings and multiline code | Keep the source URL and meaningful content, including code indentation. Remove page clutter. |
| Sync | Run twice, then edit one article | Zero uploads on the second run. Only the changed ID is uploaded on the third. |
| Recovery | The second part of a replacement fails | Keep the previous version available. Retry only the missing or failed parts. |
| Pagination | Duplicate IDs across pages, a draft and an empty body | Read both pages and count eligible IDs once. |
| Chunking | A long section with code and several headings | Keep the correct title, URL and order in every part. Respect the token budget. |
| API errors | A 429 followed by success, then a separate invalid-key case | Retry a limited number of times for 429. Fail fast on invalid credentials and keep the key out of logs. |

## Completion check

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

All checks pass without live credentials or external API calls. If time
remains, use these same commands in GitHub Actions.

If the checks pass before 06:30, use the remaining time for the
[optional chatbot](07.5-chatbot.md). Otherwise, continue to
[final review](08-submission.md).

**Outputs** · `tests/test_markdown.py`, `tests/test_sync.py`,
`tests/test_scraper.py`, `tests/test_chunker.py` and small reusable fixtures.
