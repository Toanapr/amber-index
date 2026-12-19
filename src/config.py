"""Read local settings without modifying the process environment."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True, slots=True)
class Settings:
    article_dir: Path
    api_key: str | None = field(repr=False)
    vector_store_id: str | None = None


def load_settings() -> Settings:
    values = {**dotenv_values(".env", interpolate=False), **os.environ}

    def read(name: str) -> str | None:
        return (values.get(name) or "").strip() or None

    return Settings(
        article_dir=Path(read("ARTICLE_DIR") or "data/articles").expanduser(),
        api_key=read("API_KEY"),
        vector_store_id=read("VECTOR_STORE_ID"),
    )
