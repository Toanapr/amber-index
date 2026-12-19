# Amber Index architecture

Amber Index is designed around two independent tasks. A scheduled Python job
prepares help articles and updates a managed vector store. A hosted assistant
searches that store when a reader asks a question. The job can exit between
imports because the provider keeps the searchable documents and their state.

## What runs today

The [entry point](main.py) currently performs **local checks only**. Both
commands read [settings](src/config.py), create the output directory if needed
and test write access with a temporary file.

| Command | Current behavior |
| --- | --- |
| `uv run python main.py --check` | Works offline without an API key. Leaves no probe file behind. |
| `uv run python main.py` | Also requires a nonblank `API_KEY`. It does not contact a provider or validate the key remotely. |

The [Dockerfile](Dockerfile) runs the same entry point as an unprivileged user.
Python 3.12 and the project dependencies are declared in
[`pyproject.toml`](pyproject.toml) and pinned in [`uv.lock`](uv.lock).
The [setup tests](tests/test_setup.py) cover these behaviors. The remaining
sections describe the **target design** for the [requirements](REQUIREMENTS.md).

## Target system

```mermaid
flowchart TB
    trigger["Daily cron or CLI"] -->|Start once| job["Python importer"]
    source["Zendesk"] -->|Article HTML| job
    job -->|Full articles| disk["Markdown files"]
    job -->|New or edited parts| store[("Vector store")]
    store -.->|Index status| job
    job -->|Run summary| logs["Job logs"]
    store -->|Relevant passages| assistant["Hosted assistant"]
    reader["Reader"] -->|Question| assistant
    assistant -->|Answer with source URLs| reader
```

Use one provider for indexing and retrieval. The proposed integration is
OpenAI [Responses with File Search](https://developers.openai.com/api/docs/guides/tools-file-search).
The [Assistants API was retired](https://developers.openai.com/api/docs/assistants/migration).
First verify that Playground can query a store populated through the API.
If this fails, try [Gemini File Search](https://ai.google.dev/gemini-api/docs/file-search)
with AI Studio before committing to a provider.

### Processing flow

For each article, the importer compares the SHA-256 hash of its Markdown
with the version in the store. It skips the upload only when the hash matches
and all parts are indexed. [Interrupted uploads](#synchronization-and-recovery)
resume with the missing parts.

```mermaid
flowchart TD
    cron["Railway daily cron job"] --> runner["Docker · main.py"]
    runner --> source["Zendesk API"]
    source --> clean["Parse and clean HTML"]
    clean --> markdown["Convert to Markdown"]
    markdown --> hash["SHA-256 hash"]
    hash --> changed{"New, changed<br/>or incomplete?"}
    changed -->|No| skip["Skip upload"]
    changed -->|Yes| upload["Chunk and upload via API"]
    upload --> store[("OpenAI vector store")]
    store -->|Indexing complete| metadata["Update file metadata"]
    metadata --> logs["Execution logs"]
    skip --> logs
    store -.->|Reader question| search["OpenAI File Search"]
    search --> bot["OptiBot assistant"]
    bot --> answer["Answer with article URLs"]
```

The dashed branch runs when a reader asks a question. The assistant can
search the indexed articles after the scheduled container exits.

### Component boundaries

| Component | Responsibility in the target design |
| --- | --- |
| `main.py` and `src/config.py` | Load settings, keep `--check` offline, coordinate a single import, print a summary and set the exit code. |
| `src/scraper.py` | Read public Zendesk pages with `httpx`. Return unique article IDs, titles, HTML bodies and public URLs. |
| `src/markdown.py` | Clean article HTML with BeautifulSoup, convert with `markdownify` and save one full Markdown file per article. |
| `src/chunker.py` | Turn a full article into ordered, source-labelled Markdown parts with a bounded token count. |
| `src/sync.py` | Compare local versions to remote metadata. Decide what to add, update, resume or skip. |
| `src/vector_store.py` | Isolate provider SDK calls for store lookup, file listing, upload, attachment, polling and removal. |

The assistant runs in the provider UI with the [exact system prompt](REQUIREMENTS.md#system-prompt).
Only the selected store supplies evidence. No chat server, separate vector
database or continuously running worker is needed.

## From article to searchable parts

### 1. Collect and normalize

Read the [Zendesk articles endpoint](https://developer.zendesk.com/api-reference/help_center/help-center-api/articles/)
under `https://support.optisigns.com`.

```text
GET /api/v2/help_center/en-us/sections/{section_id}/articles.json?page[size]=100
```

Start with YouTube and other video platforms (`26324076807315`), Google Apps
(`26324064516755`), Microsoft Apps (`26324023523603`) and Weather
(`26323968117139`). Follow [cursor pagination](https://developer.zendesk.com/documentation/api-basics/pagination/paginating-through-lists-using-cursor-pagination/).
Filter drafts, empty bodies and other locales. Deduplicate by article ID.
Before the first full upload, verify at least 30 eligible articles and the
YouTube guide (`360051014713`). Report a shortfall before writing to the store.

Write `<ARTICLE_DIR>/<id>-<slug>.md` in UTF-8. Include the title as H1,
then `Article URL: <html_url>` and the cleaned body. The public `html_url`
is the citation target. Remove navigation and ads. Preserve link targets,
heading order, lists and code whitespace. Convert single-column notice tables
such as TIP into blockquotes and keep data tables intact.

### 2. Identify a version

Use the Zendesk ID as the article identity even if the title changes. Compute
`content_hash` as SHA-256 of the full, normalized Markdown, including the
title and public URL. Use stable line endings and omit crawl timestamps and
volatile HTML attributes. This makes a new URL a real change while a fresh
crawl of identical content produces the same hash.

### 3. Split for retrieval

Keep the full file locally. Group sections into upload parts of at most
800 tokens using `tiktoken`, including a repeated title, heading context and
source URL. This lets a passage from the middle of a long article support a
citation. Split long sections at paragraph boundaries with up to 100 tokens
of overlap. Preserve complete steps, code fences and table rows where possible.

Upload one Markdown file per part through the Python SDK. For OpenAI, request
[static chunking](https://developers.openai.com/api/docs/guides/retrieval) of
1,600 tokens with zero overlap to avoid re-splitting small files. Verify the
applied settings. Store these attributes on each managed file.

| Attribute | Meaning |
| --- | --- |
| `managed_by` | Project marker `amber-index`. Leave unrelated files alone. |
| `article_id`, `content_hash` | Stable source identity and the version shared by all parts. |
| `chunk_index`, `chunk_count` | One-based position and expected number of parts in this version. |
| `source_url` | Public article link, also present in the text sent to the model. |

## Synchronization and recovery

Use a dedicated store and a single writer. Pin `VECTOR_STORE_ID` on the cloud
job. When only `API_KEY` is supplied, look up a uniquely named, project-owned
store. Create it only after a successful lookup finds none. Fail on an
ambiguous match or an inaccessible configured ID.

Read every page of [remote file metadata](https://developers.openai.com/api/reference/resources/vector_stores/subresources/files/methods/list)
before planning writes. Poll indexing until completion, terminal failure or a
deadline. A version is complete when **every expected position**
has a successfully indexed file. Three records for positions 1, 1 and 3 still
leave position 2 missing. Local files can disappear between runs.

| Remote state for an article | Action |
| --- | --- |
| No version exists | Upload all parts. Count `added` once all parts are ready. |
| Current hash is complete | Reuse the files and count `skipped`. Finish any pending cleanup without uploading again. |
| A different version is complete | Upload the replacement. Keep the previous version attached until the new one is complete, then detach the old files and count `updated`. |
| Current version is incomplete | Poll pending parts, reuse completed ones and retry only missing or failed positions. Count the article once when it finishes. |
| A source page is missing or a listing failed | Report the incomplete run. Never interpret absence as permission to delete an article. |

Use bounded timeouts and backoff for rate limits and temporary server errors.
After an uncertain write, reconcile remote state before sending it again.
Record an unresolved article as `failed` and continue with independent work.
Readers can briefly see both versions while indexing or after
[eventually consistent removal](https://developers.openai.com/api/docs/guides/retrieval).

## Operations

Process environment variables override `.env`. See the [template](.env.sample).
Keep the API key in local or cloud secrets. Exclude it from logs, images and
Git. `ARTICLE_DIR` defaults to `data/articles`. Mount `/app/data` to retain
Markdown after a Docker run.

The planned [Railway cron job](https://docs.railway.com/cron-jobs) uses
`0 2 * * *` (02:00 UTC, 09:00 in Vietnam). Run once, emit one summary on
stdout and exit. Use 0 for success, 1 for I/O or incomplete imports and 2
for invalid arguments or a missing required key.

For example, if one of 40 articles changed and its replacement has three
parts, the summary would look like this (expanded for readability).

```json
{
  "run_id": "example",
  "time_utc": "2026-12-19T02:00:00Z",
  "fetched": 40,
  "added": 0,
  "updated": 1,
  "skipped": 39,
  "failed": 0,
  "files_uploaded": 3,
  "files_indexed": 3,
  "chunks_indexed": 3,
  "duration_s": 18
}
```

Count each eligible article once. For a complete source scan,
`fetched = added + updated + skipped + failed`. Count files transferred
separately from files confirmed ready. `chunks_indexed` counts application
parts newly confirmed ready during this run. Provider-internal embedding
counts may differ. An unchanged rerun has zero new uploads and zero newly
indexed parts.
