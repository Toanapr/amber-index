# Amber Index

Sync public Zendesk articles to Gemini File Search. Each article keeps a
complete Markdown file and a public URL for citations.

[Implementation plan](PHASES.md) · [Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)

## Run one import

Copy [`.env.sample`](.env.sample) to `.env` and set a Gemini `API_KEY` privately.
Environment variables take precedence. Leave `VECTOR_STORE_ID` blank to find or
create `amber-index-articles`. Use one writer per store.

```sh
docker build -t main.py .
docker run --rm --network none main.py --check
docker run --rm --env-file .env main.py
```

With the key exported in your shell, use `docker run --rm -e API_KEY main.py`.
Each run fetches fresh articles, writes Markdown and emits one JSON summary.
Add `-v "$PWD/data:/app/data"` before the image name to retain the files.

## Prepare the articles

With Python 3.12 and [uv](https://docs.astral.sh/uv/), run `uv sync --locked`
then `uv run python main.py` for the same import. These optional steps need no key.

```sh
uv run python main.py --collect
uv run python main.py --convert
uv run python main.py --index --dry-run
```

The [snapshot](docs/phases/02-zendesk.md) and [Markdown](docs/phases/03-markdown.md)
go to `ARTICLE_DIR` (default `data/articles`). Docker caches the tokenizer.
To sync these saved files with a key, run `uv run python main.py --index`.
Its private `store_id` can be used to pin `VECTOR_STORE_ID`.

## Verify the results

[Railway](docs/phases/06-deployment.md) runs the importer daily at 02:00 UTC
(09:00 in Vietnam). The [cloud log](docs/last-run.log) shows the schedule
and two manual runs. Both verified 112 active parts and skipped all 40 articles.

[Sync](docs/phases/05-delta-sync.md) compares each Zendesk ID and Markdown SHA-256
with remote metadata. It keeps the previous version until all new parts are active.
Compare the [first import](docs/runs/phase-04.json) with the [Docker repeats](docs/runs/phase-05.json).

The [chunker](docs/phases/04-vector-store.md) groups sections into files of up
to 800 tokens (`cl100k_base`), including title, headings and `Article URL:`.
Long sections overlap by up to 100 tokens of whole blocks. `files_uploaded`
counts acknowledged uploads. `files_indexed` and `chunks_indexed` count newly
active parts, one per file. Gemini keeps its internal chunk count private.

Run `uv run python main.py --check-index` to verify citations and refusal.
The [AI Studio screenshot](docs/assistant-demo.png) used a [manual function response](docs/phases/04-vector-store.md#reproduce-the-ai-studio-check).
The [local chatbot](docs/phases/07.5-chatbot.md#run-locally) retrieves
[cited answers](docs/chat-demo.png) automatically from the same store.
Run `uv run pytest -q` for the [offline suite](docs/phases/07-tests.md).
