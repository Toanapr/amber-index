# Amber Index architecture

Amber Index is designed around two independent tasks. A scheduled Python job
prepares help articles and updates a managed vector store. A hosted assistant
searches that store when a reader asks a question. The job can exit between
imports because the provider keeps the searchable documents and their state.

## What runs today

The [entry point](main.py) reads [settings](src/config.py). The default
command runs one full import. Collection, conversion, the dry run and the
offline setup check work without a Gemini key.

| Command | Current behavior |
| --- | --- |
| `uv run python main.py --check` | Checks write access offline without a key. |
| `uv run python main.py --collect` | Fetches five public Zendesk sections and saves a verified HTML snapshot in `ARTICLE_DIR`. |
| `uv run python main.py --convert` | Reads the saved snapshot offline and writes one complete Markdown file per article. |
| `uv run python main.py` | Fetches fresh articles, writes Markdown, syncs changes to Gemini and prints one JSON summary. |
| `uv run python main.py --check-provider` | Uploads or reuses one sample, asks the demo question and checks the answer and File Search citation. |
| `uv run python main.py --sample-query "QUESTION"` | Returns passages from the existing Phase 01 sample. |
| `uv run python main.py --index --dry-run` | Validates the saved articles and estimates part and token counts without contacting Gemini. |
| `uv run python main.py --index` | Syncs from a validated local snapshot and its Markdown files. Includes the private store ID in the summary. |
| `uv run python main.py --check-index` | Checks a cited YouTube answer and an unrelated question using the full store. |
| `uv run python main.py --studio-query "QUESTION"` | Returns source passages from the full store for AI Studio. Neither query mode uploads files. |

The [Dockerfile](Dockerfile) packages the [sample](examples/youtube.md) and
[system prompt](prompts/optibot.txt) with the Python 3.12 job. The
[setup](tests/test_setup.py), [collection](tests/test_scraper.py),
[conversion](tests/test_markdown.py), [chunking](tests/test_chunker.py),
[indexing](tests/test_indexer.py), [sync](tests/test_sync.py) and
[provider](tests/test_provider_check.py) tests run offline. The Docker build
also caches the tokenizer. Railway runs the same Dockerfile on a
[daily schedule](docs/phases/06-deployment.md).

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

[Gemini File Search](https://ai.google.dev/gemini-api/docs/file-search) is
the selected provider. The [sample](docs/phases/01-ai-check.md) and
[full collection](docs/phases/04-vector-store.md) use separate stores
created with `models/gemini-embedding-2`. Both use `gemini-3.5-flash-lite`
through the Interactions API. Only File Search is enabled during retrieval.
The full demo uses the [function declaration](examples/search_uploaded_docs.json)
to pass verified excerpts to the model. Python handles that step automatically
in `--check-index`. The tested Playground required a manual transfer as JSON.

### Processing flow

For each article, the importer compares the SHA-256 hash of its Markdown
with the version in the store. It skips the upload only when the hash matches
and all parts are indexed. [Interrupted uploads](#synchronization-and-recovery)
resume with the missing parts.

```mermaid
flowchart TD
    cron["CLI or Railway cron at 02:00 UTC"] --> runner["Docker · main.py"]
    runner --> source["Zendesk API"]
    source --> clean["Parse and clean HTML"]
    clean --> markdown["Convert to Markdown"]
    markdown --> hash["Hash Markdown and split into parts"]
    hash --> changed{"All expected parts active<br/>in the remote listing?"}
    changed -->|Yes| cleanup["Remove obsolete documents if any"]
    changed -->|No| upload["Poll pending parts and upload missing or failed parts"]
    upload --> store[("Gemini File Search store")]
    store --> ready{"Fresh listing confirms<br/>the complete version?"}
    ready -->|Yes| cleanup
    ready -->|No| preserve["Keep previous version and report failure"]
    cleanup --> verify["Verify any deletions"]
    verify --> logs["Run summary"]
    preserve --> logs
    question["Reader question"] --> search["Gemini File Search"]
    store -.->|Indexed passages| search
    search --> bot["OptiBot assistant"]
    bot --> answer["Answer with article URLs"]
```

The dashed arrow shows the evidence retrieved for a question. The store
remains searchable after the scheduled container exits.

### Component boundaries

| Component | Responsibility in the target design |
| --- | --- |
| `main.py` and `src/config.py` | Load settings, keep `--check` offline, coordinate a single import, print a summary and set the exit code. |
| [`src/scraper.py`](src/scraper.py) | Read public Zendesk pages with `httpx`. Validate each section and return one article per ID. |
| [`src/markdown.py`](src/markdown.py) | Clean article HTML with BeautifulSoup, convert with `markdownify` and save one full Markdown file per article. |
| [`src/chunker.py`](src/chunker.py) | Turn a full article into ordered, source-labelled Markdown parts with a bounded token count. |
| [`src/indexer.py`](src/indexer.py) | Resume uploads, verify replacements, clean up obsolete documents and count outcomes. |
| [`src/sync.py`](src/sync.py) | Group remote versions, match expected positions and decide which documents can be retired. |
| [`src/vector_store.py`](src/vector_store.py) | Select the store, validate metadata and handle Gemini reads, uploads, polling and individual document deletions. |
| [`src/provider_check.py`](src/provider_check.py) | Verify model answers and return retrieved passages for AI Studio from the sample or full store. |
| [`src/retrieval.py`](src/retrieval.py) | Select a guide for ambiguous topics such as dashboard settings and comparisons of YouTube apps. |
| [`src/chat.py`](src/chat.py) and [`src/chat_api.py`](src/chat_api.py) | Serve the chat demo, validate questions and match source links against the current collection. |
| [`frontend/`](frontend/) | Render questions and replies, open verified guides and keep conversation history in the current tab. |

The [exact system prompt](REQUIREMENTS.md#system-prompt) is shared by
Python and AI Studio. The [Playground function](examples/search_uploaded_docs.json)
takes the user's question. An operator runs `--studio-query` with that
question and returns the JSON to the function response field. Python
accepts a passage only if its citation references the selected store and
matches a verified active part. A passage missing its header gets its source
line from that part's metadata. The hosted model writes the answer.
The import runs independently of this [manual demo step](docs/phases/04-vector-store.md#reproduce-the-ai-studio-check).

### Browser chat

The [Railway demo](docs/phases/10-chat-deployment.md) runs React and FastAPI
in a single service. [Dockerfile.chat](Dockerfile.chat) builds the static
assets with Node. One Uvicorn process serves those files and handles
`/api/chat` on the same origin. Only the server reads `API_KEY` and
`VECTOR_STORE_ID`. The [local setup](docs/phases/07.5-chatbot.md#run-locally)
accepts loopback hosts when `CHAT_PUBLIC_DOMAIN` is unset.
The importer image excludes frontend assets and chat dependencies.

```mermaid
sequenceDiagram
    participant UI as Browser
    participant API as FastAPI
    participant G as Gemini
    UI->>API: POST /api/chat with one question
    API->>G: Read existing store and document metadata
    G-->>API: All document pages
    API->>G: Question, exact prompt and File Search tool
    G-->>API: Answer and file citations
    API->>API: Match citations to complete active versions
    API-->>UI: Answer and up to three public article URLs
```

Each request uses the current inventory. An incomplete or ambiguous store
stops retrieval. With no verified passage, the API returns a short refusal
and an empty source list. Only the separate source list produces clickable
links. The browser renders a limited set of Markdown elements in replies.

For YouTube setup, playback, app comparisons, playlists and Power BI
dashboards, [guide selection](src/retrieval.py) identifies an article by
its Zendesk ID.
When present, its ID scopes the [File Search query](src/provider_check.py)
and the subsequent citation check. Search hints accompany the question.
The five-line system prompt stays unchanged. Other questions and collections
without the selected guide use the full store. A short Zendesk link can
resolve to a canonical URL only from a verified passage for that request.
Recognized refusals discard incidental citations even when the model
mentions supported products as examples.
The [browser evaluation](docs/phases/09-retrieval.md#run-the-evaluation)
exercises this path separately from the offline tests.

Both modes allow three simultaneous searches. Locally the limits are ten
questions per address and thirty total per minute. The public service
requires the configured HTTPS origin for browser submissions. It uses
[Railway's client IP header](https://docs.railway.com/networking/public-networking/specs-and-limits)
to limit each address to five questions per minute. The shared limits are
15 per minute and 100 per rolling 24 hours. These counters reset when the
process restarts. The demo has no user accounts.

## From article to searchable parts

### 1. Collect and normalize

Read the [Zendesk articles endpoint](https://developer.zendesk.com/api-reference/help_center/help-center-api/articles/)
under `https://support.optisigns.com`.

```text
GET /api/v2/help_center/en-us/sections/{section_id}/articles.json?page[size]=100
```

Read YouTube and other video platforms (`26324076807315`), Google Apps
(`26324064516755`), Microsoft Apps (`26324023523603`), Weather
(`26323968117139`) and YouTube and Social Media Integrations
(`26319006646035`). Follow [cursor pagination](https://developer.zendesk.com/documentation/api-basics/pagination/paginating-through-lists-using-cursor-pagination/).
Filter drafts, empty bodies and other locales. Keep the newest `updated_at`
for each ID. Each section must yield eligible articles. Require at least 30
unique IDs overall and the YouTube guide (`360051014713`).

The [collection command](docs/phases/02-zendesk.md#run-the-collector)
writes `<ARTICLE_DIR>/zendesk.json` in ID order. Each record preserves
the original HTML, public URL, title, ID, section ID and update time.
Only a complete scan can replace the previous snapshot. The daily command
uses the same normalized text for the saved files, hashes and upload parts.

The [offline converter](docs/phases/03-markdown.md) reads the snapshot
and writes `<ARTICLE_DIR>/<id>-<slug>.md` in UTF-8. Each file begins with
the title as H1 and `Article URL: <html_url>`. Relative paths stay relative.
Local links use the rendered heading IDs. The converter keeps code whitespace,
turns notice tables into blockquotes and preserves rows in data tables.

The converter stages the batch before replacing individual files. If a
title changes, it removes the prior filename for that ID only when its
bytes still match the local `.markdown-files.json` entry. Articles absent
from the snapshot are left alone. Upload decisions use remote metadata.

### 2. Identify a version

Use the Zendesk ID as the article identity even if the title changes. Compute
`content_hash` as SHA-256 of the full, normalized Markdown, including the
title and public URL. Use stable line endings and omit crawl timestamps and
volatile HTML attributes. This makes a new URL a real change while a fresh
crawl of identical content produces the same hash.

### 3. Split for retrieval

Keep the full file locally. Group sections into upload parts of at most
800 tokens estimated with `tiktoken` (`cl100k_base`), including a repeated
title, heading context and source URL. Read block ranges with MarkdownIt to
keep lists, tables and code intact. Long sections carry over up to 100 tokens
of complete trailing blocks when they fit. Oversized fences repeat their
delimiters and tables repeat their headers. Refuse a row too large to fit
by itself. Gemini may count tokens differently.

Upload one Markdown file per part through the Python SDK. Gemini handles
[internal chunking](https://aistudio.google.com/docs/file-search#chunking-configuration).
The importer counts its own parts after confirming document state. Include
these custom metadata fields at upload time.

| Attribute | Meaning |
| --- | --- |
| `managed_by` | Project marker `amber-index`. Leave unrelated files alone. |
| `article_id`, `content_hash` | Stable source identity and the version shared by all parts. |
| `chunk_index`, `chunk_count` | One-based position and expected number of parts in this version. |
| `source_url` | Public article link, also present in the text sent to the model. |
| `part_hash` | SHA-256 of this part, including repeated context, for comparison on retry. |

## Synchronization and recovery

Both the daily command and `--index` use the [same sync logic](docs/phases/05-delta-sync.md).
Use the daily command for fresh data. A saved snapshot passed to `--index`
can replace a newer version if the snapshot is stale.

Use a dedicated store and a single writer. Pin `VECTOR_STORE_ID` on the cloud
job using the full `fileSearchStores/...` resource name. When only `API_KEY`
is supplied, look up the unique display name `amber-index-articles`. Keep
the `amber-index-phase-01` sample store separate. Create a store only when
a successful lookup finds none. Fail on an ambiguous match or inaccessible
configured ID. Verify document ownership before changing any existing data.

Read every page of [document metadata](https://aistudio.google.com/api-reference/file-search/documents/list-documents)
before planning writes. Poll the upload operation, check for errors and
wait for each document to reach `STATE_ACTIVE` before the deadline.
A version is complete when **every expected position** has a successfully
indexed file. Three records for positions 1, 1 and 3 still
leave position 2 missing. Local files can disappear between runs.

| Remote state for an article | Action |
| --- | --- |
| No version exists | Upload all parts. Count `added` once all parts are ready. |
| Current hash is complete | Reuse the files and count `skipped`. Finish any pending cleanup without uploading again. |
| A different version is complete | Upload the replacement. Keep the previous version attached until the new one is complete, then remove the old managed documents and count `updated`. |
| Current version is incomplete | Poll pending parts, reuse completed ones and retry only missing or failed positions. Count the article once when it finishes. |
| A source page is missing or a listing failed | Report the incomplete run. Never interpret absence as permission to delete an article. |

After uploads, read the full inventory again before deleting anything.
Only remove [documents](https://ai.google.dev/api/file-search/documents)
for a current source ID with a verified complete version. Confirm deletions
with another listing. During an interrupted edit, citation checks use the
previous complete version. If two complete versions remain, the check stops
until cleanup resolves the ambiguity.

Use bounded retries on reads. Send each write once and check remote state
before retrying. Log unresolved article IDs to stderr and continue with
independent articles. Authorization and rate-limit errors stop further writes.

## Operations

Process environment variables override `.env`. See the [template](.env.sample).
Keep the API key in local or cloud secrets. Exclude it from logs, images and
Git. `ARTICLE_DIR` defaults to `data/articles`. Mount `/app/data` to retain
Markdown after a Docker run.

The [Railway cron job](https://docs.railway.com/cron-jobs) runs in the
`daily-import` service in `production`. Its [service configuration](deploy/railway.graphql)
sets `0 2 * * *` (02:00 UTC, 09:00 in Vietnam) with restarts disabled.
One replica runs the Docker entry point with no public endpoint or volume.
Separate deployments use the same Gemini store. A CLI upload deploys a
specific revision, so [deploy again](docs/phases/06-deployment.md#deploy-the-importer)
after changing the runtime code.

The importer emits one JSON summary on stdout and exits with 0 for success,
1 for I/O errors or incomplete imports, and 2 for invalid arguments or a
missing key. The [sanitized Railway log](docs/last-run.log) pairs the
effective service settings with the deployed revision and per-run summaries.

For example, if one of 40 articles changed and its replacement has three
parts, the summary would look like this (expanded for readability).

```json
{
  "run_id": "example",
  "time_utc": "2026-12-19T02:00:00Z",
  "fetched": 40,
  "planned_parts": 112,
  "added": 0,
  "updated": 1,
  "skipped": 39,
  "failed": 0,
  "files_uploaded": 3,
  "files_indexed": 3,
  "chunks_indexed": 3,
  "active_parts": 112,
  "inventory_verified": true,
  "duration_s": 18
}
```

Count each eligible article once. For a complete source scan,
`fetched = added + updated + skipped + failed`. Count files transferred
separately from files confirmed ready. `chunks_indexed` counts application
parts newly confirmed ready during this run. Provider-internal embedding
counts may differ. An unchanged rerun has zero new uploads and zero newly
indexed parts. A failed listing or an incomplete article makes the run fail.
If a stage aborts before the import finishes, the summary names it in
`error_stage`. See the [local run logs](docs/runs/phase-05.json).
