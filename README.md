# Amber Index

Amber Index turns public Zendesk articles into Markdown with source URLs.
Gemini File Search currently uses a single sample. Full indexing is next.

## Implementation plan

**[Eight phases and progress](PHASES.md)** · [Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)

| Stage | Phases |
| --- | --- |
| Prepare the source | [01 Provider check](docs/phases/01-ai-check.md) · [02 Zendesk](docs/phases/02-zendesk.md) · [03 Markdown](docs/phases/03-markdown.md) |
| Build and run the index | [04 Indexing](docs/phases/04-vector-store.md) · [05 Incremental sync](docs/phases/05-delta-sync.md) · [06 Deployment](docs/phases/06-deployment.md) |
| Verify delivery | [07 Automated tests](docs/phases/07-tests.md) · [08 Final review](docs/phases/08-submission.md) |

## Quick start

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). From the repository
root, run the following commands without an API key.

```sh
uv sync --locked
uv run python main.py --check
uv run python main.py --collect
uv run python main.py --convert
```

The [collector](docs/phases/02-zendesk.md) saves `data/articles/zendesk.json`.
The [offline converter](docs/phases/03-markdown.md) writes one UTF-8
`<id>-<slug>.md` per article next to it. Set `ARTICLE_DIR` to change the directory.

## Verify Gemini File Search

Copy [`.env.sample`](.env.sample) to `.env` if needed. Set `API_KEY` privately
to a Gemini API key. Environment variables override the file.

```sh
uv run python main.py --check-provider
```

Python uploads or reuses [one sample](examples/youtube.md) in a test store
and checks Gemini's answer and citation on every run. Follow the
[AI Studio instructions](docs/phases/01-ai-check.md#reproduce-the-ai-studio-check)
to pass the retrieved passages to the Playground. The full import is pending.

## Docker

```sh
docker build -t amber-index:dev .
docker run --rm --network none amber-index:dev --check
mkdir -p data/articles
articles="$PWD/data/articles:/app/data/articles"
docker run --rm --user "$(id -u):$(id -g)" -v "$articles" amber-index:dev --collect
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$articles" amber-index:dev --convert
docker run --rm --env-file .env amber-index:dev --check-provider
```

## Development

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```
