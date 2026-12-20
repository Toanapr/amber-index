# Amber Index

[Try OptiBot](https://amber-index-chat.up.railway.app/) or [run it locally](docs/phases/07.5-chatbot.md#run-locally).
It searches [46 OptiSigns guides](docs/phases/09-retrieval.md) with Gemini File Search.
Railway [syncs changes](docs/phases/05-delta-sync.md) daily at 02:00 UTC.
[View the latest run](docs/last-run.log).

## Run one import

Copy [`.env.sample`](.env.sample) to `.env` and set your Gemini `API_KEY`.
`VECTOR_STORE_ID` is optional.

```sh
docker build -t main.py .
docker run --rm --env-file .env main.py
```

With Python 3.12 and [uv](https://docs.astral.sh/uv/), run `uv sync --locked`
then `uv run python main.py`. [Test offline](docs/phases/07-tests.md) with `uv run pytest -q`.

Python saves one Markdown file per article and splits it by heading into
chunks of up to 800 tokens with at most 100 tokens of overlap.
[`files_indexed` and `chunks_indexed`](docs/phases/04-vector-store.md#read-the-summary)
count newly indexed chunks, one per upload. Gemini's internal count is unavailable.

[AI Studio](docs/phases/04-vector-store.md#reproduce-the-ai-studio-check)
used a manual function response. The [Railway demo](docs/phases/10-chat-deployment.md)
retrieves sources automatically.

[![AI Studio answers the YouTube question and cites the guide](docs/assistant-demo.png)](docs/assistant-demo.png)

[Verification](docs/phases/08-submission.md) · [Plan](PHASES.md) ·
[Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)
