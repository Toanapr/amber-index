# Phase 04 · Populate the vector store

[← Markdown](03-markdown.md) · [All phases](../../PHASES.md) · [Next → Incremental sync](05-delta-sync.md)

**Planned time** · 02:00–03:15 · 75 minutes

**Verified on December 19, 2026** with Gemini File Search and a manual
function response in the AI Studio Playground.

Use the provider verified in Phase 01 and the complete Markdown files from
Phase 03. The assistant must be able to cite the source of a passage even
when that passage comes from the middle of a long article.

## Tasks

- [x] Use a dedicated store for the full collection. Read `API_KEY` from the
      environment and honor `VECTOR_STORE_ID` when configured. Otherwise,
      look up the full store by a unique display name. Create one only
      if no match exists. Stop on multiple matches. Keep the sample separate
      and verify ownership from the custom metadata on each document.
- [x] Keep each original Markdown file intact. For upload, split by heading
      and keep related steps together. Repeat the title, section context
      and `Article URL:` in each part.
- [x] Limit each part to 800 tokens including the source. When splitting a
      long section, overlap by up to 100 tokens. Keep code blocks and table
      rows together where possible.
- [x] Upload each part as a Markdown file through the Python SDK. Attach
      the [file attributes](../../ARCHITECTURE.md#3-split-for-retrieval)
      including the article ID, SHA-256 of the full Markdown, position,
      part count and public URL.
- [x] Check the [Gemini File Search configuration](https://ai.google.dev/gemini-api/docs/file-search).
      Record application part counts separately from internal provider chunks.
- [x] Poll upload operations and confirm `STATE_ACTIVE` before the deadline.
      Adapt the [AI Studio query](01-ai-check.md#reproduce-the-ai-studio-check)
      to the full collection, accepting all managed article sources. Reuse
      the [exact system prompt](../../REQUIREMENTS.md#system-prompt).

## Run the indexer

The [default import](../../README.md#run-one-import) runs all stages.
To inspect the Markdown in `data/articles` first, run each stage from the
repository root. The first three commands need no key.

```sh
uv run python main.py --collect
uv run python main.py --convert
uv run python main.py --index --dry-run
uv run python main.py --index
uv run python main.py --check-index
```

The dry run validates the snapshot, checks each saved Markdown file against
its conversion and estimates the token count. It ignores unrelated files.
It needs no key. The first local dry run may fetch the `cl100k_base`
tokenizer. The [Docker image](../../Dockerfile) caches it at build time.

Set a Gemini `API_KEY` in the environment or a private `.env` for the live
commands. Leave `VECTOR_STORE_ID` empty on the first import. Python looks
for the unique display name `amber-index-articles` and creates the store if
absent. Copy the returned `store_id` in the form `fileSearchStores/...` to
`VECTOR_STORE_ID` to pin that store. An invalid or inaccessible ID stops
the run. Use a single writer for this store.

The importer checks ownership and part hashes before writing. It polls
pending parts, reuses active ones and uploads only missing or failed parts.
A retry after an uncertain write starts with a fresh listing. [Phase 05](05-delta-sync.md)
adds safe replacement of edited articles and verification after cleanup.

## Read the summary

The indexer writes progress to stderr and one JSON summary to stdout.
Keep the raw summary private because it contains the resource name.

| Field | Meaning |
| --- | --- |
| `fetched`, `planned_parts` | Articles in the verified input and the number of upload parts they require. |
| `added`, `updated`, `skipped`, `failed` | First completions, replacements, unchanged articles and failures. Phase 04 logs predate `updated`. |
| `files_uploaded` | Uploads acknowledged during this run. An accepted file may still fail indexing. |
| `files_indexed`, `chunks_indexed` | Newly active files and application parts. One Markdown file represents one part. |
| `active_parts` | All expected part positions confirmed active, including files from previous runs. |
| `inventory_verified` | Whether a full listing confirmed the final state. A failed verification or incomplete article produces exit code 1. |

The [chunker](../../src/chunker.py) counts the title, public source line and
section headings in its 800-token limit. An oversized section carries up to
100 tokens of complete blocks into the next part when space permits.
[Gemini File Search](https://ai.google.dev/gemini-api/docs/file-search)
uses `models/gemini-embedding-2` and its own automatic splitting. The
[document API](https://ai.google.dev/api/file-search/documents) reports
readiness without exposing internal embedding counts.

## Reproduce the AI Studio check

1. Run `--check-index` for a read-only Python check using the full store.
   It reproduces the function call through the Interactions API, checks
   the YouTube steps and verifies the citation. A separate File Search
   request tests an unrelated question about baking bread.
2. Start a fresh AI Studio chat with the [same settings and function declaration](01-ai-check.md#reproduce-the-ai-studio-check)
   as Phase 01. Ask **“How do I add a YouTube video?”**
3. Use `--studio-query` with the exact `query` in the function call.
   The [sample command](01-ai-check.md#reproduce-the-ai-studio-check)
   uses a different store.

   ```sh
   uv run python main.py --studio-query "How do I add a YouTube video?"
   ```

4. Paste only the JSON from stdout into **Enter a function response** and
   select **Send**. This manual step supplies unique cited passages from the
   full store. AI Studio generates the final answer. No API key, store ID
   or generated answer is part of the function response.

## Completion check

The December 19, 2026 snapshot produced **112 parts from 40 articles**.
Sizes ranged from 132 to 800 tokens including context. The 67,114-token
estimate includes the repeated source lines, headings and overlap. All 208
top-level lists, 59 blockquotes and four tables fit intact.

### Import and recovery

The first local run timed out on part one of the Microsoft Meeting Room
guide (article `4406214738707`). It continued with the remaining articles,
reported one incomplete article and exited with code 1. The store contained
109 active parts. No part of that guide was active.

The retry uploaded exactly three files. A fresh collection in an empty
directory produced 40 identical Markdown hashes. A new Docker container
then mounted that directory read-only and skipped every article. These
were manual runs. See the [sanitized summaries](../runs/phase-04.json)
for UTC timestamps, run IDs and durations.

| Run | Added | Skipped | Failed | Uploaded | Indexed files | New parts | Active parts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First import | 39 | 0 | 1 | 109 | 109 | 109 | 109 |
| Resume | 1 | 39 | 0 | 3 | 3 | 3 | 112 |
| Fresh Docker repeat | 0 | 40 | 0 | 0 | 0 | 0 | 112 |

An independent listing matched all 112 active documents to their expected
article IDs, version hashes, part hashes, positions, counts and public URLs.
There were no duplicate positions. The Phase 01 store still contained its
original active sample.

### Retrieval results

![AI Studio answer with the single-video guide URL](../assistant-demo.png)

| Check | Observed result |
| --- | --- |
| AI Studio Playground | A fresh chat requested `search_uploaded_docs` with the full question, including the question mark. The operator pasted the CLI's two retrieved passages as JSON. The answer gave five steps and one `Article URL:` line. |
| YouTube citation | Following Google's redirect notice opened the [single-video guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns). The answer covered **Files/Assets → Apps → YouTube**, pasting the video URL and selecting **Save**. |
| API check | Local Python and Docker both returned five steps and one source line with the same function declaration and five-line prompt. A question about baking sourdough bread received a refusal with no instructions or file citations. |
| Other sources | A Docker `--studio-query` about weather returned six distinct excerpts from the [Weather Apps guide](https://support.optisigns.com/hc/en-us/articles/360017964153-How-to-Use-Weather-Apps-in-OptiSigns). |

Direct File Search answers sometimes linked the correct guide without the
required source label. The full check therefore uses [function calling](https://ai.google.dev/gemini-api/docs/function-calling)
for the demo. It passes the retrieved text to Gemini and validates the
model's answer without editing it. The hosted Playground still needs the
manual response in step 4.

**Outputs** · [Chunker](../../src/chunker.py), [indexer](../../src/indexer.py),
[Gemini adapter](../../src/vector_store.py) and [run summaries](../runs/phase-04.json).
