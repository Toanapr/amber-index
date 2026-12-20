# Phase 09 · Retrieval quality and evaluation

[← Submission review](08-submission.md) · [All phases](../../PHASES.md) · [Local chat](07.5-chatbot.md#run-locally)

**Verified locally on December 19, 2026 (UTC).** The [run record](../runs/phase-09.json)
summarizes the import and browser results without transcripts or credentials.

## Baseline

The first manual review of 26 local chat turns (23 distinct questions)
found 23 passes, two partial answers and one unexpected refusal. Three
repeat questions exposed inconsistent results. The original collection
contained 40 guides in 112 active parts.

| Question | Observed problem | Expected evidence |
| --- | --- | --- |
| Play a YouTube playlist | Two refusals | The dedicated playlist guide explains how to paste a playlist URL and save the asset. |
| Compare the YouTube apps | A Live Schedule link alone, then a refusal | The overview covers single videos, channels and scheduled live streams. |
| Display a Power BI dashboard | Report rotation appeared in dashboard instructions | Dashboards show a single view. Only reports can rotate through pages. |

## Tasks

- [x] Collect the public YouTube and Social Media Integrations section.
      Verify the added guides and repeat the import with zero new uploads.
- [x] Improve evidence selection for related apps and ambiguous settings.
      Keep the [system prompt](../../REQUIREMENTS.md#system-prompt) unchanged.
      Cite only complete, active versions from the configured store.
- [x] Verify [local chat refusals](../../tests/test_chat_api.py) when a reply
      mixes valid and invalid sources or a link points to a different guide
      from the one displayed.
- [x] Automate the 26 turns and three repeats. Check expected article IDs,
      key instructions, refusals, source limits and response times.
- [x] Add offline regression tests. Keep live evaluation opt-in and
      separate from CI and the daily job.
- [x] Review a complete live run, compare it with the baseline and
      document limitations. Keep secrets and chat transcripts out of Git.
- [x] Deploy the five-section importer to Railway and verify both a manual
      run and a scheduled run against the same store.

## What changed

The [playlist article](https://support.optisigns.com/hc/en-us/articles/360059386254-How-to-Use-the-YouTube-Playlist-App-with-OptiSigns)
lives in a different section from the single-video guide. Adding section
`26319006646035` brought in six guides and eight parts. The local import
skipped all 40 existing articles. A fresh Docker run verified all 120 parts
and uploaded zero files. Run a fresh import before using `--index` on an
old four-section snapshot.

The [guide selection rules](../../src/retrieval.py) recognize the three
topics above plus single-video setup and playback. When the intended
guide is present, the
[File Search metadata filter](https://ai.google.dev/gemini-api/docs/file-search)
uses its numeric ID. The server checks the returned citations against
the same guide's complete version. Short links such as
`/hc/en-us/articles/360051014713` resolve to the full public URL only if
Gemini supplied a matching verified passage. A missing guide leaves the
original search across all uploaded documents available.

The first replay also caught a link-only answer to a playback question
and a refusal with incidental Google Docs and Power BI citations. Manual
review found a channel app suggestion in a Vietnamese single-video answer.
The follow-up changes distinguish setup from playback, remove incidental
links on recognized refusals and flag channel suggestions in setup answers.

## Run the evaluation

Start the [local chatbot](07.5-chatbot.md#run-locally) with the updated
store. In a second terminal, install Chromium once and run the replay.

```sh
(cd frontend && npx playwright install chromium --only-shell)
npm --prefix frontend run eval:live
```

The [runner](../../frontend/evaluation/live.ts) uses Node.js 24 and Chromium
on `127.0.0.1:8000`. It sends 29 separate chat requests using live Gemini
quota and respects the local rate limit. Each turn starts on a clean page.
Answers, links, timings and flags go to `logs/chat-eval-*/results.json`.
Keep transcripts local. Any flag produces a nonzero exit code.

The [checks](../../frontend/evaluation/cases.ts) compare the displayed
links with the API response, match article IDs and key phrases, enforce
the source and bullet limits and check the exact refusal for unrelated
questions. Review the answers against their sources. Phrasing can vary,
and a keyword match cannot verify every claim. The
[offline tests](../../frontend/tests/evaluation.spec.ts) intercept chat
requests and run with `npm --prefix frontend test` without Gemini access.

## Completion check

The original manual review accepted 23 of 26 answers. The first automated
run flagged turns 23 and 26. A new check for inappropriate YouTube Channel
suggestions also flags turn 19 in both the original and first replay.
The table uses the final checks on all three sets of saved responses.
The three repeats are counted separately.

| Chromium run | Main turns | Repeats | Median time for main turns | HTTP errors |
| --- | ---: | ---: | ---: | ---: |
| Original collection | 22/26 | 0/3 | 6.90 s | 0 |
| First replay | 23/26 | 3/3 | 6.99 s | 0 |
| Final replay | 26/26 | 3/3 | 7.23 s | 0 |

The final run returned the correct guide for playlist setup, the YouTube
app comparison and Power BI dashboard setup on both attempts. All three
Vietnamese questions passed. The nine unrelated and adversarial requests
received a refusal with no links. All six distinct public sources returned
HTTP 200 with the expected article title.

The separate Docker `--check-index` demo passed after its built-in retry
for a missing `Article URL:` label. The browser runner sent each scheduled
turn once. The offline suite passed 256 Python tests and 14 Chromium tests,
both Ruff checks, the frontend build and the non-root Docker checks.

## Limits and deployment

The rules cover specific guide topics and common English and Vietnamese
phrasing. Other questions still rely on Gemini's full-store retrieval.
The evaluation measures this sample and can flag valid paraphrases.
The [required prompt](../../prompts/optibot.txt) and the manual
[AI Studio step](04-vector-store.md#reproduce-the-ai-studio-check) are unchanged.

Railway deployed the importer from
[`f17336e`](https://github.com/Toanapr/amber-index/commit/f17336e13ded3fabc79f21b9c1107217a3d5cb3c)
on December 20, 2026 (UTC). [GitHub Actions](https://github.com/Toanapr/amber-index/actions/runs/50566814779)
passed the Python, Docker and browser jobs for that revision. The
[original production log](../runs/phase-09-railway.json) records the five-section import and
the daily schedule. The chat remains local.

| Trigger on December 20 | Importer start (UTC) | Articles skipped | Files uploaded | Active parts | Failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| Manual | 01:48:38 | 46 | 0 | 120 | 0 |
| Scheduled | 02:02:04 | 46 | 0 | 120 | 0 |

Both runs exited after verifying the inventory. The configured time is
02:00 UTC. [Railway](https://docs.railway.com/cron-jobs) allows a few minutes
of variation in the actual start time. The log records Railway's container
timestamps separately from the importer's start time.

### Follow-up deployment

After [CI passed](https://github.com/Toanapr/amber-index/actions/runs/50570844339),
Railway ran [`4cb706e`](https://github.com/Toanapr/amber-index/commit/4cb706e3df1b10c7c95b60d709d2d7b8be62d604)
twice on December 20. Both [checks](../last-run.log) were manual. The first
updated the YouTube Live Schedule guide after [heading cleanup](03-markdown.md#completion-check),
uploaded two parts and skipped 45 guides. The repeat skipped all 46 guides
and uploaded nothing. Both verified 120 active parts with zero failures.
