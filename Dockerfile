FROM ghcr.io/astral-sh/uv:0.13.13 AS uv
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
ENV TIKTOKEN_CACHE_DIR=/app/token-cache
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY main.py ./
COPY src/ ./src/
COPY examples/youtube.md examples/search_uploaded_docs.json ./examples/
COPY prompts/optibot.txt ./prompts/
# A checkout created with umask 077 still needs to be readable by the job.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/data \
    && chown app:app /app/data \
    && chmod -R u=rwX,go=rX main.py src examples prompts
USER app
ENTRYPOINT ["python", "main.py"]
