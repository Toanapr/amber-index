# Amber Index

OptiBot searches [46 OptiSigns guides](docs/phases/09-retrieval.md) with Gemini File Search.
Railway [syncs changes](docs/phases/05-delta-sync.md) daily at 02:00 UTC.
[View the latest run](docs/last-run.log).

## Frontend Demo

**[Try OptiBot](https://amber-index-chat.up.railway.app/)** · [Run locally](docs/phases/07.5-chatbot.md#run-locally) · [View a sample answer](docs/chat-demo.png)

Select **“How do I add a YouTube video?”** and open the guide under **Sources**.
The [React app](docs/phases/10-chat-deployment.md) uses FastAPI to retrieve sources automatically.
The [AI Studio demo](docs/phases/04-vector-store.md#reproduce-the-ai-studio-check) used a manual function response.

<a href="docs/chat-home.webp"><img src="docs/chat-home.webp" width="40%" alt="OptiBot chat with a question box and suggestions for YouTube, weather and Google Calendar"></a>
<a href="docs/assistant-demo.png"><img src="docs/assistant-demo.png" width="57%" alt="AI Studio answers the YouTube question and cites the OptiSigns guide"></a>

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

[Verification](docs/phases/08-submission.md) · [Plan](PHASES.md) ·
[Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)
