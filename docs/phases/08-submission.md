# Phase 08 · Review the submission

[← Local chatbot](07.5-chatbot.md) · [All phases](../../PHASES.md) · [Next → Retrieval quality](09-retrieval.md)

**Reviewed on December 19, 2026 (UTC).** The review started from a signed-out
[public checkout](https://github.com/Toanapr/amber-index/tree/25c94e52e26481b6e9e1955337685007fa309966).
The [local run record](../runs/phase-08.json) identifies that revision and
the two packaging changes used for the final Docker checks.

## Evidence by requirement

| Area | What to inspect | Result |
| --- | --- | --- |
| Collection and conversion | [Markdown samples and fixtures](03-markdown.md#completion-check) · [File checks](../runs/phase-08.json) | 40 distinct Zendesk IDs produced 40 files. Source URLs and hashes matched. All 142 emitted internal links had targets. |
| API upload | [First import and recovery](../runs/phase-04.json) · [Python uploader](../../src/vector_store.py) | The first pass indexed 109 parts. A retry added the missing three. All 112 were active at review. |
| Hosted assistant | [AI Studio screenshot](../assistant-demo.png) · [Reproduction steps](04-vector-store.md#reproduce-the-ai-studio-check) | The answer gives five steps and links to the [single-video guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns). |
| Daily job | [Railway configuration](../../deploy/railway.graphql) · [Original cloud log](../runs/phase-06.json) | Railway confirmed `0 2 * * *`. Both recorded manual executions skipped 40 articles and uploaded zero files. |
| Change detection | [Live repeats](../runs/phase-08.json) · [Simulated edits and recovery](05-delta-sync.md#simulated-changes-and-recovery) | Each fresh container found the same 112 active parts. Offline fixtures exercised new articles, edits and interrupted uploads. |
| Tests | [GitHub Actions](https://github.com/Toanapr/amber-index/actions/runs/50527148462) · [Test coverage](07-tests.md) | 227 Python tests, both Ruff checks, the frontend build and seven Chromium tests passed on the reviewed revision. |

## Reproduce the checks

Run these commands from the repository root with Python 3.12, uv and Docker.
Installation and the Docker build require network access. These checks
use no credentials.

```sh
uv sync --frozen
uv run python main.py --check
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
docker build -t main.py .
docker run --rm --network none main.py --check
```

For a live import, set `API_KEY` privately in your shell. With this key
alone the importer finds or creates the unique `amber-index-articles`
store. Use a dedicated store with a single writer. To select an existing
store by ID, use the [environment template](../../.env.sample) and
[README command](../../README.md#run-one-import).

```sh
docker run --rm -e API_KEY main.py
docker run --rm -e API_KEY main.py
uv run python main.py --check-index
```

Each import prints one JSON summary and exits. If the collection is
unchanged, the second run should report `skipped` equal to `fetched`,
`inventory_verified: true` and zero failures or uploads. To retain the
snapshot and Markdown, add `-v "$PWD/data:/app/data"` before the image
name with a writable `data` directory. The third review run used this
mount with the pinned store. An offline dry run of the saved files found
112 parts with a maximum of 800 tokens.

## Completion check

- [x] Compare all five [prompt lines](../../prompts/optibot.txt) with the
      assignment. Check the AI Studio question, Files/Assets → Apps →
      YouTube, pasting a URL, Save and the cited article.
- [x] Render the README with the screenshot on one A4 and one US Letter page.
      Link the setup instructions, chunk counts, cloud evidence and tests.
- [x] Build the [optional local chat](07.5-chatbot.md#run-locally) from the
      checkout. Ask “How do I add a YouTube video?” in a fresh Chromium
      session and open the cited guide. The read-only CLI check also
      verified that a bread question received no recipe or citations.
- [x] Verify the [non-root image](../../tests/check_image.py) with ordinary
      and owner-only file permissions. The image starts offline and excludes
      the local settings, frontend, chat dependencies and Python caches
      from the checkout.
- [x] Review the repository name and public history. Check the Docker
      layers, screenshots and logs for credentials. The original assignment,
      private settings and generated articles are absent from the checkout.
- [x] Retrieve the published evidence without signing in. All 25 checked
      documents, configuration files, screenshots and logs matched the
      public checkout byte for byte.

## Limits of the evidence

- The tested AI Studio Playground needed a manual function response.
  Python retrieved the cited passages from the API-populated store.
  The [local chatbot](../chat-demo.png) handles retrieval automatically.
- The [original cloud log](../runs/phase-06.json) records the deployed importer revision
  and two manual runs. The next scheduled run at review time was
  December 20 at 02:00 UTC. A GitHub push does not update this CLI deployment.
- The source of one [broken heading link](03-markdown.md#completion-check)
  had no destination. The conversion kept its label as text. Missing articles
  are never removed solely because they disappear from a scan.
