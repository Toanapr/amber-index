# Amber Index

Import public Zendesk articles into Gemini File Search. Each article keeps
its own Markdown file and a public URL for citations.

[Eight phases and progress](PHASES.md) · [Requirements](REQUIREMENTS.md) · [Architecture](ARCHITECTURE.md)

## Prepare the articles

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). No key is needed here.

```sh
uv sync --locked
uv run python main.py --check
uv run python main.py --collect
uv run python main.py --convert
uv run python main.py --index --dry-run
```

[Collection](docs/phases/02-zendesk.md) and [conversion](docs/phases/03-markdown.md)
write `zendesk.json` and one `<id>-<slug>.md` per article in `data/articles`.
Override the path with `ARTICLE_DIR`. The first local dry run downloads
the tokenizer if it is missing. Docker includes it.

## Index and verify

Copy [`.env.sample`](.env.sample) to `.env` if needed and set a Gemini `API_KEY`
privately. Environment variables take precedence. Leave `VECTOR_STORE_ID` blank
to find or create `amber-index-articles`. Pin the returned `store_id` to reuse
that exact store. The [sample check](docs/phases/01-ai-check.md) is separate.

```sh
uv run python main.py --index
uv run python main.py --check-index
```

The [indexer](docs/phases/04-vector-store.md) groups sections into Markdown
parts of at most 800 tokens (`cl100k_base`), including title, headings and
`Article URL:`. Long sections repeat up to 100 tokens of whole blocks.
Each part is one uploaded file. `files_indexed` and `chunks_indexed` count
parts newly confirmed active. Gemini's [document listing](https://ai.google.dev/api/file-search/documents)
does not expose its internal chunk count. The [manual runs](docs/runs/phase-04.json)
show 112 active parts and zero uploads on an unchanged repeat.
Replacing edited articles is planned for [Phase 05](docs/phases/05-delta-sync.md).

The [AI Studio screenshot](docs/assistant-demo.png) shows the cited answer.
[Reproduce it](docs/phases/04-vector-store.md#reproduce-the-ai-studio-check)
by pasting the JSON from `--studio-query` into the function response field.

## Docker and development

After preparing the articles above, mount them read-only for indexing.

```sh
docker build -t amber-index:dev .
docker run --rm --network none amber-index:dev --check
docker run --rm --env-file .env -v "$PWD/data/articles:/app/data/articles:ro" \
  amber-index:dev --index
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```
