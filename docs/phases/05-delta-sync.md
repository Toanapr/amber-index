# Phase 05 · Sync only changes

[← Indexing](04-vector-store.md) · [All phases](../../PHASES.md) · [Next → Deployment](06-deployment.md)

**Planned time** · 03:15–04:30 · 75 minutes

Fetch the source on each run. Use the shared store to recognize completed
work even when a new container starts with an empty filesystem.

## Tasks

- [ ] Read every page of remote file metadata. Group project-owned files
      by article ID, content hash and part position.
- [ ] Compare SHA-256 hashes of normalized Markdown, including title, URL
      and body. Exclude crawl time, upload time and decorative HTML.
- [ ] Apply the decisions below. After an interrupted request, check remote
      state before retrying. Never delete an article solely because it was
      absent from one fetch.
- [ ] Connect the pipeline to `main.py`. Emit one [run summary](../../ARCHITECTURE.md#operations)
      with a run ID, UTC timestamp, article outcomes, upload and indexing
      counts, and elapsed time.

| State | Action |
| --- | --- |
| New ID | Upload all parts. Count `added` once every part is ready. |
| Same hash, complete version | Finish any pending cleanup, count `skipped` and upload nothing. |
| Changed hash | Index the replacement in full, then detach the previous version and count `updated`. |
| Incomplete version | Reuse ready parts, poll pending ones and retry missing or failed positions. On failure, preserve the previous complete version, log the ID, count `failed` and continue. |

## Completion check

Start with N articles and use the same test store throughout. Simulate the
edits with fixtures. Compare the actual logs with the following expectations.

| Run | Input | Expected outcome |
| --- | --- | --- |
| 1 | Empty store | `added=N`, `failed=0` |
| 2 | Unchanged input, fresh process | `skipped=N`, `files_uploaded=0`, `chunks_indexed=0` |
| 3 | Add one article and edit an existing one | `added=1`, `updated=1`, `skipped=N-1` |

Each eligible ID has one final outcome. Interrupt an update midway, retry
and check that all parts are present with no duplicate positions or stale
version after cleanup.

**Outputs** · `src/sync.py`, `main.py` and two comparable logs. Keep the first
import log from Phase 04 and the unchanged second run against the same store.
