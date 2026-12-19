# Phase 08 · Review the submission

[← Automated tests](07-tests.md) · [All phases](../../PHASES.md)

**Planned time** · 06:30–07:30 · 60 minutes

A reviewer should be able to follow the one-page README, run the project
from a clean clone and inspect the cited answer and daily job output.

## Capture the assistant demo

- [x] Connect the full store from Phase 04, confirm the
      [system prompt](../../REQUIREMENTS.md#system-prompt) and start a
      fresh conversation in [AI Studio](04-vector-store.md#reproduce-the-ai-studio-check).
      Use the full-store query from Phase 04 and disclose the manual function
      response when reproducing the demo.
- [x] Ask **“How do I add a YouTube video?”** Compare the response with the
      [original guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns).
      Check for Files/Assets → Apps → YouTube, pasting the URL and selecting Save.
- [x] Save [`docs/assistant-demo.png`](../assistant-demo.png) with the question, up to five answer
      bullets and one to three working `Article URL:` lines. Include the
      single-video guide. Keep secrets and personal account details out of view.

## Finish the one-page README

- [ ] Describe the goal, [configuration template](../../.env.sample) and
      commands for running locally with Python or Docker.
- [ ] Identify the provider and API. Explain chunk boundaries, how indexing
      counts are measured and how the job identifies changes.
- [ ] Include the daily schedule, a link to real logs or the most recent
      sanitized run artifact, the demo screenshot and any remaining limitations.
- [ ] If [Phase 7.5](07.5-chatbot.md) shipped, verify the chatbot link or
      local run instructions from a reviewer's browser. Keep the AI Studio
      screenshot alongside the optional demo.

## Reproduce from a clean clone

- [ ] Run `uv sync --frozen`, `uv run pytest -q` and `uv run ruff check .`.
      Repeat the [Docker checks](06-deployment.md) using only documented settings.
- [ ] Verify at least 30 distinct Markdown articles with source URLs. Match
      the file count to the eligible article count. Rerunning against the
      same input should produce zero uploads.
- [ ] Check the repository name and commit history. Verify that Git history,
      the image, logs and screenshots contain no credentials. Exclude private
      working notes and the original assignment PDF.
- [ ] Open all evidence with the same access a reviewer would have. Confirm
      the screenshot is legible and compare the results with the
      [review criteria](../../PHASES.md#review-criteria).

## Completion check

The [delivery checklist](../../REQUIREMENTS.md#delivery-checklist) is complete.
Use the final 30 minutes for issues that prevent a reviewer from running
or verifying the project. At eight hours, document unfinished work and stop.
