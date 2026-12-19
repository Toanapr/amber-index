# Phase 01 · Verify the AI provider

[All phases](../../PHASES.md) · [Next → Zendesk collection](02-zendesk.md)

**Planned time** · 00:00–00:30 · 30 minutes

**Verified on 2026-12-19** with Gemini File Search and Gemini 3.5 Flash Lite.
The Python check runs end to end. The AI Studio Playground check requires
one manual step to return the search result to a function call.

## Tasks

- [x] Try the live OptiBot on a trial account and check its citation.
- [x] Confirm API access, check project limits and create a separate test store.
- [x] Prepare a short [Markdown sample](../../examples/youtube.md) from the
      [single-video guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns).
- [x] Upload through Python, wait for an active document and verify retrieval
      from the same store with web search off.
- [x] Set the [exact system prompt](../../prompts/optibot.txt) in AI Studio and
      verify a cited answer to **“How do I add a YouTube video?”**

## Run the API check

Set `API_KEY` to a Gemini key in a private `.env` or the process environment.
Run these commands from the repository root.

```sh
uv sync --locked
uv run python main.py --check-provider
```

This command uses the dedicated `amber-index-phase-01` store. It ignores
`VECTOR_STORE_ID` to keep the sample out of the full collection. On the
first run, Python creates the store, uploads one Markdown file with source
metadata and waits for `STATE_ACTIVE`. Subsequent runs reuse that document
after checking its hash and metadata. Ambiguous stores and unexpected
documents stop the check without deleting anything.

The [Gemini File Search](https://ai.google.dev/gemini-api/docs/file-search)
request uses only this store. The check verifies a provider citation with
the expected store and article URL, the setup steps and the visible source
line. Each run makes a model request, even if the upload is skipped.
Check [project limits](https://aistudio.google.com/rate-limit) before testing.

Some live answers linked the correct article but omitted the `Article URL:`
label. The check reports this and retries the question once with the same
prompt. It fails if the label is still missing. For transient errors the SDK
can make up to three attempts per read or model request. Store creation and
file uploads use a single attempt to avoid duplicates.

## Reproduce the AI Studio check

The Playground session used here had no direct File Search store selector.
Use [function calling](https://ai.google.dev/gemini-api/docs/function-calling)
to pass retrieved passages from the same store to the hosted model.

1. Open a [new chat](https://aistudio.google.com/prompts/new_chat?model=gemini-3.5-flash-lite).
   Paste the five [prompt lines](../../prompts/optibot.txt) into **System
   instructions**. Turn off Google Search, Google Maps and URL context.
2. Enable **Function calling**. In **Edit function declarations → Code
   Editor**, paste the [JSON declaration](../../examples/search_uploaded_docs.json)
   and save. Ask **“How do I add a YouTube video?”**
3. Run the following command with the exact `query` shown in the
   `search_uploaded_docs` call. The observed call omitted the question mark.
   Use `--sample-query` here and [`--studio-query` for the full collection](04-vector-store.md#reproduce-the-ai-studio-check).

   ```sh
   uv run python main.py --sample-query "How do I add a YouTube video"
   ```

4. Paste only the returned JSON into **Enter a function response** and
   select **Send**. The command returns deduplicated source passages from
   Gemini's file citations. It never includes the generated answer or
   uploads a file. AI Studio writes its own answer from those passages.

## Completion check

| Check | Observed result |
| --- | --- |
| Live OptiBot | Four numbered steps and a link to article `360051014713`. Its navigation included **+ Create** before **Apps**. |
| Python upload | One active Markdown document and one application chunk. The provider's internal embedding count is unknown. |
| Repeat run in Docker | One active document, one skipped article and zero new uploads. |
| AI Studio | Five bullets covering **Files/Assets → Apps → YouTube**, pasting the video URL and selecting **Save**. The single `Article URL:` link opened article `360051014713`. |
| Unrelated query | The Python tool returned an empty list of passages for a question about baking bread. |

This sample is a condensed guide for a single retrieval check. Use the full
store in [Phase 04](04-vector-store.md) and capture the submission screenshot
in [Phase 08](08-submission.md).
