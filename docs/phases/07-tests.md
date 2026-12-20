# Phase 07 · Test the pipeline

[← Deployment](06-deployment.md) · [All phases](../../PHASES.md) · [Next → Optional chatbot](07.5-chatbot.md)

**Planned time** · 05:30–06:30 · 60 minutes

**Verified on December 19, 2026 (UTC).** All 201 tests passed locally and
in a Python 3.12 Linux container with networking disabled. Both Ruff checks
passed. No live credentials were needed.

## Tasks

- [x] Reuse the [guide](../../tests/fixtures/guide.html) and [code](../../tests/fixtures/code.html)
      fixtures in a two-page Zendesk response. Simulate pending, active
      and failed documents in a [shared fake store](../../tests/conftest.py).
- [x] Check article IDs, part positions, file hashes and upload counts across
      fresh workspaces. Keep the last complete version available during a retry.
- [x] Run the suite and style checks. Add the same commands to
      [GitHub Actions](../../.github/workflows/checks.yml).

## What the tests verify

| Area | Scenario | Verified behavior |
| --- | --- | --- |
| [Markdown](../../tests/test_markdown.py) | A TIP table, relative links, headings, code and page clutter | Rendered instructions retain the citation, links and code whitespace. Navigation, scripts and marketing footers disappear. |
| [Pagination](../../tests/test_scraper.py) | An older duplicate, a draft and an empty body across two pages | Only the latest eligible version survives. A failed second page preserves the previous snapshot. |
| [Chunking](../../tests/test_chunker.py) | A long script between sibling headings | Every part fits the budget, repeats the correct context and preserves code lines in order. |
| [Daily import](../../tests/test_sync.py) | Run twice, then edit one article | The repeat uploads nothing. Editing a title or public URL uploads only the changed ID. An incomplete scan stops before opening the store. |
| [Recovery](../../tests/test_indexer.py) | A replacement fails on part two or remains pending | The previous version stays citable. A retry reuses active parts, including a pending upload that completed later. |
| [SDK errors](../../tests/test_vector_store.py) | A transient 429, a persistent 429 and rejected credentials | Reads recover or stop after three attempts. Invalid credentials fail on the first attempt. The importer initiates each write once. |

The tests simulated an HTTP 400 response with `API_KEY_INVALID` during
upload and cleanup. The importer stops further writes on that error.
An invalid document still allows independent articles to finish.
With logging set to `INFO`, the SDK tests also check that retry messages
and upload URLs keep mock credentials and session identifiers out of logs.

## Completion check

Install the locked dependencies once. The remaining commands run offline.

```sh
uv sync --locked
uv run --locked --offline python main.py --check
uv run --locked --offline pytest -q
uv run --locked --offline ruff check .
uv run --locked --offline ruff format --check .
```

Every test runs in a temporary directory with local credentials cleared.
`pytest-socket` blocks network access. `respx` intercepts HTTP requests,
including those from the Gemini SDK using the application's retry settings.
The sync tests use a fresh article directory for every invocation while the
in-memory store survives between invocations within one test.

Unit tests count characters for deterministic split boundaries. In a
separate offline check, the production Docker image used its cached
`cl100k_base` tokenizer against the saved 40-article snapshot.
`--index --dry-run` produced 112 planned parts with a maximum of 800 tokens.

The workflow runs on pull requests and pushes to `main`. The results above
come from local runs. The [original cloud log](../runs/phase-06.json) covers the
separate [Phase 06 deployment](06-deployment.md).
