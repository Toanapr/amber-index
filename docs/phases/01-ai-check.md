# Phase 01 · Verify the AI provider

[All phases](../../PHASES.md) · [Next → Zendesk collection](02-zendesk.md)

**Planned time** · 00:00–00:30 · 30 minutes

Start with one article. The key question is whether the hosted assistant can
find a document uploaded through the API and cite its public URL.

## Tasks

- [ ] Create a trial account and ask the live support bot how to add a YouTube
      video. Note how it presents the steps and links to the documentation.
- [ ] Check API access, usage limits and permission to create a store. Try
      [OpenAI Playground](https://developers.openai.com/resources/playground)
      with Responses and [File Search](https://developers.openai.com/api/docs/guides/tools-file-search).
      Follow the [migration guide](https://developers.openai.com/api/docs/assistants/migration)
      for older Assistants API examples.
- [ ] Prepare a Markdown sample from the [YouTube guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns).
      Include the title, an `Article URL:` line with its public link and the
      instructions for creating a YouTube app.
- [ ] Read the API key from the environment. Upload the sample to a test store
      with Python, wait for indexing, connect the same store in the hosted UI
      and turn off web search.
- [ ] Use the [system prompt](../../REQUIREMENTS.md#system-prompt) verbatim.
      Start a new conversation and ask **“How do I add a YouTube video?”**

## Completion check

The answer covers **Files/Assets → Apps → YouTube**, pasting the URL and
selecting **Save**. The cited link opens article `360051014713`. Record the
chosen provider and how to connect the store. Capture the final screenshot
in [Phase 08](08-submission.md) after indexing the full collection.

If API access or store selection fails, repeat this check with
[Gemini File Search](https://ai.google.dev/gemini-api/docs/file-search) and
Google AI Studio. Choose one working provider. Keep all uploads in the
Python script and all credentials out of the documentation.
