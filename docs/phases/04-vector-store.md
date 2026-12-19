# Phase 04 · Populate the vector store

[← Markdown](03-markdown.md) · [All phases](../../PHASES.md) · [Next → Incremental sync](05-delta-sync.md)

**Planned time** · 02:00–03:15 · 75 minutes

Use the provider verified in Phase 01 and the complete Markdown files from
Phase 03. The assistant must be able to cite the source of a passage even
when that passage comes from the middle of a long article.

## Tasks

- [ ] Use a dedicated store for the full collection. Read `API_KEY` from the
      environment and honor `VECTOR_STORE_ID` when configured. Otherwise,
      look up the store by project name and ownership marker. Create one
      only if no match exists. Stop on multiple matches.
- [ ] Keep each original Markdown file intact. For upload, split by heading
      and keep related steps together. Repeat the title, section context
      and `Article URL:` in each part.
- [ ] Limit each part to 800 tokens including the source. When splitting a
      long section, overlap by up to 100 tokens. Keep code blocks and table
      rows together where possible.
- [ ] Upload each part as a Markdown file through the Python SDK. Attach
      the [file attributes](../../ARCHITECTURE.md#3-split-for-retrieval)
      including the article ID, SHA-256 of the full Markdown, position,
      part count and public URL.
- [ ] For OpenAI, request [static chunking](https://developers.openai.com/api/docs/guides/retrieval)
      at 1,600 tokens with zero overlap, then verify the applied settings.
      For Gemini, check the corresponding [File Search configuration](https://ai.google.dev/gemini-api/docs/file-search).
- [ ] Poll file status with a deadline. Connect the full store to the hosted UI
      using the [exact system prompt](../../REQUIREMENTS.md#system-prompt).

## Completion check

1. Check that every article has all expected part positions. Log articles,
   uploaded files, successfully indexed files and indexed application chunks
   separately.
2. Count a chunk only when its file is ready. Explain this measure in the
   README because the [file listing](https://developers.openai.com/api/reference/resources/vector_stores/subresources/files/methods/list)
   does not report the provider's internal chunk count.
3. Ask **“How do I add a YouTube video?”** and check the citation against
   the single-video guide. Ask an unrelated question and verify that the
   assistant avoids inventing instructions.

**Outputs** · `src/chunker.py`, `src/vector_store.py`, a reusable store ID
and the first import summary.
