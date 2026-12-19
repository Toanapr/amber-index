FROM ghcr.io/astral-sh/uv:0.13.13 AS uv
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/data \
    && chown app:app /app/data
COPY main.py ./
COPY src/ ./src/
COPY examples/youtube.md ./examples/
COPY prompts/optibot.txt ./prompts/
USER app
ENTRYPOINT ["python", "main.py"]
