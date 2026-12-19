# Amber Index

A Python project for turning help-center articles into searchable Markdown.
The current entry point checks configuration and write access locally. Article
ingestion and indexing are planned.

## Quick start

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). Run from the repository root.

```sh
uv sync --locked
uv run python main.py --check
```

The check creates `data/articles/` if needed, tests write access and removes its
temporary file. It needs no API key and makes no network requests.

## Configuration

Copy `.env.sample` to `.env` for local settings. Environment variables override
the file. Keep `.env` private.

| Variable | Purpose |
| --- | --- |
| `API_KEY` | Required when running without `--check`. Only its presence is checked. |
| `VECTOR_STORE_ID` | Optional identifier for an existing document store. |
| `ARTICLE_DIR` | Output directory. Defaults to `data/articles`. |

## Docker

```sh
docker build -t amber-index:dev .
docker run --rm --network none amber-index:dev --check
```

## Development

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```
