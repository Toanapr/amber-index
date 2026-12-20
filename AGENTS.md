# Working on Amber Index

Amber Index is a Python 3.12 job that turns public help articles into
searchable Markdown. The hosted assistant answers questions from the indexed
articles. Keep the importer small enough to run once in a fresh container.

## Start a task

1. Run `git status --short --branch` and preserve unrelated changes.
2. Find the relevant phase in [PHASES.md](PHASES.md) and read its checklist
   under [docs/phases/](docs/phases/). Use [REQUIREMENTS.md](REQUIREMENTS.md)
   for acceptance criteria and [ARCHITECTURE.md](ARCHITECTURE.md) for design.
3. Inspect the code and tests before assuming a planned feature exists.
   Keep changes focused on the requested task. Write repository documentation,
   code comments and commit messages in English.

## Develop and verify

Run commands from the repository root. Use `uv` to manage dependencies and
keep [pyproject.toml](pyproject.toml) and [uv.lock](uv.lock) in sync.

```sh
uv sync --locked
uv run python main.py --check
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

For changes to the CLI, dependencies or container, verify the image too.

```sh
docker build -t amber-index:dev .
docker run --rm --network none amber-index:dev --check
```

- Keep `main.py` responsible for orchestration and exit codes. Put reusable
  logic in `src/` and isolate provider SDK calls from conversion and sync logic.
- Keep `--check` offline and usable without credentials. A successful check
  proves local readiness only. Verify live indexing and cloud runs separately.
- Add regression tests under `tests/`. Use `tmp_path` for generated files,
  small HTML fixtures for conversion, `respx` for HTTP and a fake store for
  sync tests. The default suite must run without live API calls.
- For documentation changes, verify relative links, heading anchors and any
  changed Mermaid diagrams.

## Protect data and citations

- Read settings through [src/config.py](src/config.py). Environment variables
  override `.env`. Document new settings in [`.env.sample`](.env.sample) with
  blank secrets. Keep keys out of Git, Docker images, screenshots and logs.
- Preserve headings, relative links and code whitespace. Use the public
  `html_url` in each `Article URL:` line. Keep the
  [assistant prompt](REQUIREMENTS.md#system-prompt) verbatim.
- Use the Zendesk ID for identity and SHA-256 of normalized Markdown for
  versioning. Read remote metadata before uploading. A matching hash is
  sufficient to skip only when every expected part is indexed.
- Keep the last complete version until its replacement is ready. Retry only
  missing or failed parts. Never delete articles based on an incomplete scan.
  Exercise the [repeatability checks](REQUIREMENTS.md#repeatability-checks).
- Count article outcomes separately from file and chunk totals. Report
  partial failures and exit nonzero when an import is incomplete.

## Finish a task

- Update the phase checklist and [progress table](PHASES.md#implementation-phases)
  only for work verified against its completion check. Label examples and
  manual runs accurately. Keep the [README](README.md) within one page.
- Review `git diff --check` and `git status --short`. Inspect new files before
  staging. Keep generated articles and private configuration out of commits.
- Summarize what changed, which checks passed and what remains unverified.
