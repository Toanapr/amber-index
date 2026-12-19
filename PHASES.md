# Amber Index implementation plan

[README](README.md) · [Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)

Start with one article and verify that the assistant can cite it. Then
index at least 30 articles and prove that a second run uploads nothing
when the source is unchanged.

**Current progress.** The Python environment and the Docker image both pass
the [offline setup check](README.md#quick-start). Article ingestion, retrieval
and the daily cloud job still need to be implemented and verified.

## Eight phases

Each phase links to a task list and a completion check. The plan allows
**7 hours 30 minutes for implementation and review** plus **30 minutes for
fixes**. Time windows are estimates measured from the start of the build.

| Phase | Budget | Status | Completion check |
| --- | ---: | --- | --- |
| [01 · Verify the AI provider](docs/phases/01-ai-check.md) | 30 min | Planned | The hosted assistant cites a single article uploaded by Python. |
| [02 · Collect Zendesk articles](docs/phases/02-zendesk.md) | 45 min | Setup ready | The collection contains at least 30 distinct articles, including the YouTube guide. |
| [03 · Convert HTML to Markdown](docs/phases/03-markdown.md) | 45 min | Planned | Each article has its own file. Three sample checks confirm links, headings and code survive conversion. |
| [04 · Populate the vector store](docs/phases/04-vector-store.md) | 75 min | Planned | The full collection is searchable and the indexing counts are recorded. |
| [05 · Sync only changes](docs/phases/05-delta-sync.md) | 75 min | Planned | A repeat run uploads nothing. An edit triggers uploads for only the affected article. |
| [06 · Deploy the daily job](docs/phases/06-deployment.md) | 60 min | Docker ready | A cloud run finishes, emits a summary and has a daily schedule. |
| [07 · Test the pipeline](docs/phases/07-tests.md) | 60 min | Planned | Offline tests cover conversion, retries, interrupted updates and recovery. |
| [08 · Review the submission](docs/phases/08-submission.md) | 60 min | Planned | A reviewer can reproduce the run and open the screenshot and logs. |

## Sequencing and fallback

- **Start with [Phase 01](docs/phases/01-ai-check.md).** The main uncertainty is
  whether the provider UI can query the same store populated through the API.
- **If access is blocked after 30 minutes**, continue with Phases 02 and 03 and
  their offline tests. Resolve provider access before uploading the full
  collection in Phase 04. Use the hosted UI for the demo.
- **Reserve 07:30–08:00 for fixes.** Prioritize failures that block a clean run
  or leave a result unverifiable. Add CI only if time permits. At the eight-hour
  mark, record any gaps and stop.

## Review criteria

| Area | Points | Phases | Evidence |
| --- | ---: | --- | --- |
| [Collection and Markdown quality](REQUIREMENTS.md#article-collection-and-markdown) | 25 | 02–03 | At least 30 Markdown files and examples of preserved formatting. |
| [API upload and retrieval](REQUIREMENTS.md#assistant-and-indexing) | 20 | 01, 04 | Python upload path, indexing summary and screenshot with a source URL. |
| [Daily synchronization](REQUIREMENTS.md#daily-synchronization) | 15 | 05–06 | Cloud schedule, run logs and an unchanged run with zero uploads. |
| [Code clarity and README](REQUIREMENTS.md#delivery-checklist) | 10 | All, reviewed in 08 | Focused commits, a configuration template and reproducible commands. |
| [Automated tests](REQUIREMENTS.md#project-quality-checks) | +5 | 07 | Repeatable success and failure cases without live credentials. |
