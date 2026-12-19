# Amber Index implementation plan

[README](README.md) · [Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)

Start with one article and verify that the assistant can cite it. Then
index at least 30 articles and prove that a second run uploads nothing
when the source is unchanged.

**Current progress.** [Phase 05](docs/phases/05-delta-sync.md) connects
collection, conversion and indexing in one command. [Fresh Docker runs](docs/runs/phase-05.json)
skipped all 40 unchanged articles. Offline tests verified that an interrupted
update resumes with only the missing parts.

## Eight phases

The eight core phases allow **7 hours 30 minutes for implementation and
review** plus **30 minutes for fixes**. Time windows are measured from the
start of the build. Phase 7.5 is an optional chatbot demo that uses time
saved in the earlier phases.

| Phase | Budget | Status | Completion check |
| --- | ---: | --- | --- |
| [01 · Verify the AI provider](docs/phases/01-ai-check.md) | 30 min | Verified with a manual UI step | The hosted assistant cites a single article uploaded by Python. |
| [02 · Collect Zendesk articles](docs/phases/02-zendesk.md) | 45 min | Verified with 40 articles | The collection contains at least 30 distinct articles, including the YouTube guide. |
| [03 · Convert HTML to Markdown](docs/phases/03-markdown.md) | 45 min | Verified with 40 files | Each article has its own file. Three sample checks confirm links, headings and code survive conversion. |
| [04 · Populate the vector store](docs/phases/04-vector-store.md) | 75 min | Verified with 40 articles | All 112 parts are active. AI Studio cited the single-video guide. |
| [05 · Sync only changes](docs/phases/05-delta-sync.md) | 75 min | Verified locally | Live repeats uploaded nothing. Fixture edits and recovery touched only the affected articles. |
| [06 · Deploy the daily job](docs/phases/06-deployment.md) | 60 min | Local Docker verified | A cloud run finishes, emits a summary and has a daily schedule. |
| [07 · Test the pipeline](docs/phases/07-tests.md) | 60 min | Planned | Offline tests cover conversion, retries, interrupted updates and recovery. |
| [7.5 · Full-stack chatbot](docs/phases/07.5-chatbot.md) | Time saved | Optional, planned | A reviewer types a question in the browser and gets a cited answer without pasting JSON. |
| [08 · Review the submission](docs/phases/08-submission.md) | 60 min | [Demo captured](docs/assistant-demo.png) | A reviewer can reproduce the run and open the screenshot and logs. |

## Next steps and time limits

- **Next up is [Phase 06](docs/phases/06-deployment.md).** Deploy the
  importer to Railway, configure the daily schedule and save a cloud run log.
- **Start [Phase 7.5](docs/phases/07.5-chatbot.md) only if Phase 07 finishes
  early.** Preserve the full hour for [final review](docs/phases/08-submission.md)
  starting at 06:30. Keep the required AI Studio screenshot either way.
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
