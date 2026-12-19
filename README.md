# Amber Index

A Python job for turning public help articles into searchable Markdown.
The one-article check works with Gemini File Search. Full ingestion and
daily synchronization are planned.

## Implementation plan

**[Eight phases and progress](PHASES.md)** · [Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)

| Stage | Phases |
| --- | --- |
| Prepare the source | [01 Provider check](docs/phases/01-ai-check.md) · [02 Zendesk](docs/phases/02-zendesk.md) · [03 Markdown](docs/phases/03-markdown.md) |
| Build and run the index | [04 Indexing](docs/phases/04-vector-store.md) · [05 Incremental sync](docs/phases/05-delta-sync.md) · [06 Deployment](docs/phases/06-deployment.md) |
| Verify delivery | [07 Automated tests](docs/phases/07-tests.md) · [08 Final review](docs/phases/08-submission.md) |

## Quick start

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). From the repository root,
run the offline setup check. It tests write access without credentials.

```sh
uv sync --locked
uv run python main.py --check
```

## Verify Gemini File Search

Copy [`.env.sample`](.env.sample) to `.env` if needed. Set `API_KEY` privately
to a Gemini API key. Environment variables override the file.

```sh
uv run python main.py --check-provider
```

Python uploads or reuses [one sample](examples/youtube.md) in a dedicated
test store, then asks Gemini how to add a YouTube video. The check requires
a File Search citation and the expected public URL in the answer.
One active sample counts as one application chunk. A repeat run reports
zero new uploads and still makes a model request.

Follow the [AI Studio instructions](docs/phases/01-ai-check.md#reproduce-the-ai-studio-check)
to pass retrieved passages to the Playground through Function calling.
`VECTOR_STORE_ID` is reserved for the full import. `ARTICLE_DIR` defaults to
`data/articles`. Running without a flag still checks only local setup and
the presence of `API_KEY`.

## Docker

```sh
docker build -t amber-index:dev .
docker run --rm --network none amber-index:dev --check
docker run --rm --env-file .env amber-index:dev --check-provider
```

## Development

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```
