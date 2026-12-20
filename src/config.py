"""Read local settings without modifying the process environment."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

SECTION_IDS = (
    26324076807315,  # YouTube & Other Video Platforms
    26324064516755,  # Google Apps
    26324023523603,  # Microsoft Apps
    26323968117139,  # Weather
    26319006646035,  # YouTube & Social Media Integrations (playlists and captions)
)
YOUTUBE_ARTICLE_ID = 360051014713
MIN_ARTICLES = 30


@dataclass(frozen=True, slots=True)
class Settings:
    article_dir: Path
    api_key: str | None = field(repr=False)
    vector_store_id: str | None = None
    public_domain: str | None = None


def load_settings() -> Settings:
    values = {**dotenv_values(".env", interpolate=False), **os.environ}

    def read(name: str) -> str | None:
        return (values.get(name) or "").strip() or None

    return Settings(
        article_dir=Path(read("ARTICLE_DIR") or "data/articles").expanduser(),
        api_key=read("API_KEY"),
        vector_store_id=read("VECTOR_STORE_ID"),
        public_domain=read("CHAT_PUBLIC_DOMAIN"),
    )
