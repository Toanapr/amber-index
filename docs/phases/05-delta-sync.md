# Phase 05 · Sync only changes

[← Indexing](04-vector-store.md) · [All phases](../../PHASES.md) · [Next → Deployment](06-deployment.md)

**Planned time** · 03:15–04:30 · 75 minutes

**Verified on December 19, 2026.** Fresh Docker containers fetched 40 live
articles and reused all 112 Gemini documents. Separate offline containers
tested edits and recovery against a shared fake store.

## Tasks

- [x] Read every page of remote metadata before writing. Group managed
      documents by article ID, Markdown SHA-256 and part position.
- [x] Hash the normalized title, public URL and body. Ignore timestamps
      and decorative HTML.
- [x] Check remote state after interrupted requests. Keep the previous
      complete version available until its replacement is ready. Leave
      articles absent from the scan alone.
- [x] Connect collection, conversion and sync in [main.py](../../main.py).
      Emit one [run summary](../../ARCHITECTURE.md#operations) with a run ID,
      UTC timestamp, article outcomes, file and part counts, and duration.

## Run and recover

Set a Gemini `API_KEY` in the environment or a private `.env`. Use the
[Docker command](../../README.md#run-one-import) or run locally with Python 3.12.

```sh
uv sync --locked
uv run python main.py
uv run pytest -q tests/test_sync.py tests/test_indexer.py tests/test_vector_store.py
```

The default command fetches Zendesk every time. Use `--index` only when the
saved snapshot and Markdown are the intended source. Both commands use the
same [sync decisions](../../src/sync.py).

| State | Action |
| --- | --- |
| New article | Upload all parts and count `added` once the article is complete. |
| Matching, complete version | Finish any pending cleanup, count `skipped` and upload nothing. |
| Changed article | Confirm the replacement in a fresh listing, remove prior documents for that ID and verify cleanup before counting `updated`. |
| Incomplete version | Reuse active parts, poll pending ones and retry missing or failed positions. Count unresolved articles as `failed` and log their IDs. |

A partial import exits with code 1. Rerun the same command against the same
store. The importer reads the store again before making any writes. A cleanup
failure alone requires no new uploads. A missing key exits with code 2.

## Completion check

### Live Gemini runs

The [Phase 04 import and retry](../runs/phase-04.json) populated the store.
Two fresh containers ran `docker run --rm -e API_KEY main.py` without a
volume. A third pinned the same store and mounted an empty directory at
`/app/data`. It retained 40 Markdown files identical to the local originals.
All three [manual runs](../runs/phase-05.json) exited with code 0, skipped
40 articles and recorded zero uploads and zero newly indexed parts.

### Simulated changes and recovery

Each row below represents a fresh local Docker container with the network
disabled. Mock Zendesk responses supplied the source. Only the fake store
persisted between runs. The [recorded summaries](../runs/phase-05.json)
separate the fixture results from the live runs.

| Run | Added | Updated | Skipped | Failed | Uploaded | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First import | 30 | 0 | 0 | 0 | 30 | 0 |
| Repeat | 0 | 0 | 30 | 0 | 0 | 0 |
| Add one, edit one | 1 | 1 | 29 | 0 | 2 | 0 |
| Repeat after changes | 0 | 0 | 31 | 0 | 0 | 0 |
| Interrupt a new edit on part 2 of 3 | 0 | 0 | 30 | 1 | 1 | 1 |
| Resume with parts 2 and 3 | 0 | 1 | 30 | 0 | 2 | 0 |
| Repeat after recovery | 0 | 0 | 31 | 0 | 0 | 0 |

During the interruption, the citation check accepted the previous complete
version. After recovery, the store held 33 unique active positions across
31 articles with no stale versions. The [regression tests](../../tests/test_sync.py)
also cover lost upload responses, failed indexing, incomplete listings,
cleanup failures, source omissions and independent edits in the same batch.
