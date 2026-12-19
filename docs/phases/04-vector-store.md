# Phase 04 · Populate the vector store

[← Markdown](03-markdown.md) · [All phases](../../PHASES.md) · [Next → Incremental sync](05-delta-sync.md)

**Planned time** · 02:00–03:15 · 75 minutes

Use the provider verified in Phase 01 and the complete Markdown files from
Phase 03. The assistant must be able to cite the source of a passage even
when that passage comes from the middle of a long article.

## Tasks

- [ ] Use a dedicated store for the full collection. Read `API_KEY` from the
      environment and honor `VECTOR_STORE_ID` when configured. Otherwise,
      look up the full store by a unique display name. Create one only
      if no match exists. Stop on multiple matches. Keep the sample separate
      and verify ownership from the custom metadata on each document.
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
- [ ] Check the [Gemini File Search configuration](https://ai.google.dev/gemini-api/docs/file-search).
      Record application part counts separately from internal provider chunks.
- [ ] Poll upload operations and confirm `STATE_ACTIVE` before the deadline.
      Adapt the [AI Studio query](01-ai-check.md#reproduce-the-ai-studio-check)
      to the full collection, accepting all managed article sources. Reuse
      the [exact system prompt](../../REQUIREMENTS.md#system-prompt).

## Completion check

1. Check that every article has all expected part positions. Log articles,
   uploaded files, successfully indexed files and indexed application chunks
   separately.
2. Count a chunk only when its file is ready. Explain this measure in the
   README because the [document listing](https://ai.google.dev/api/file-search/documents)
   does not report the provider's internal chunk count.
3. Ask **“How do I add a YouTube video?”** and check the citation against
   the single-video guide. Ask an unrelated question and verify that the
   assistant avoids inventing instructions.

**Outputs** · `src/chunker.py`, `src/vector_store.py`, a reusable store ID
and the first import summary.
