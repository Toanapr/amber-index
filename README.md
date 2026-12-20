# Amber Index

OptiBot searches [46 Zendesk guides](docs/phases/09-retrieval.md) via Gemini File Search.
[Railway](docs/phases/06-deployment.md) runs daily at 02:00 UTC.
[Manual and scheduled runs](docs/last-run.log) verified 120 active parts with zero uploads.

## Run one import

Copy [`.env.sample`](.env.sample) to `.env` and set a Gemini `API_KEY`.
`VECTOR_STORE_ID` is optional.

```sh
docker build -t main.py .
docker run --rm --env-file .env main.py
```

With an exported key, use `docker run --rm -e API_KEY main.py`.
[Mount a directory](docs/phases/08-submission.md#reproduce-the-checks) to keep the files.
With Python 3.12 and [uv](https://docs.astral.sh/uv/), run `uv sync --locked`
then `uv run python main.py`. Run `uv run pytest -q` for [offline tests](docs/phases/07-tests.md).

The importer saves one Markdown file per article in `data/articles`.
[Sync](docs/phases/05-delta-sync.md) skips complete versions with matching
Zendesk IDs and Markdown SHA-256 hashes.

Python splits articles by heading into [upload files](docs/runs/phase-04.json)
of up to 800 tokens with at most 100 tokens of overlap. `files_indexed` and
`chunks_indexed` count newly active parts, one per file. Gemini does not
expose its internal chunk count.

[AI Studio](docs/phases/04-vector-store.md#reproduce-the-ai-studio-check)
used a manual function response. The [local chat](docs/phases/07.5-chatbot.md#run-locally)
retrieves sources automatically. [Replay the chat checks](docs/phases/09-retrieval.md#run-the-evaluation).

[![AI Studio answers the YouTube question and cites the guide](docs/assistant-demo.png)](docs/assistant-demo.png)

[Verification](docs/phases/08-submission.md) · [Plan](PHASES.md) ·
[Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)
