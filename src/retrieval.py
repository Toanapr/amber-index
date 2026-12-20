"""Disambiguate overlapping support guides before a Gemini File Search."""

import re
from dataclasses import dataclass

from src.config import YOUTUBE_ARTICLE_ID


@dataclass(frozen=True, slots=True)
class Guide:
    article_id: int
    guidance: str


YOUTUBE_OVERVIEW = Guide(
    YOUTUBE_ARTICLE_ID,
    'Look up "Which YouTube App Should I Use?" in the YouTube overview. '
    "Explain each requested option using that comparison.",
)
YOUTUBE_SETUP = Guide(
    YOUTUBE_ARTICLE_ID,
    'Use "Creating a YouTube App" for a single video. Give the steps through saving '
    "the asset in the user's language. Omit other apps and optional settings.",
)
YOUTUBE_PLAYBACK = Guide(
    YOUTUBE_ARTICLE_ID,
    'Use "Playback Options" for this video. Give the relevant field names and an '
    "accepted time format in up to three bullets in the user's language.",
)
YOUTUBE_PLAYLIST = Guide(
    360059386254,
    "Use the YouTube Playlist app guide for the setup steps and supported settings.",
)
POWER_BI = Guide(
    360024859713,
    'Check "How It Works" and the setup steps in the Power BI guide. '
    "Distinguish dashboard page behavior from reports. "
    "Keep report-only settings out of dashboard setup steps.",
)


def select_guide(question: str) -> Guide | None:
    """Narrow known ambiguities. Leave other questions open to the full store."""
    text = " ".join(question.casefold().split())
    youtube = re.search(r"\byoutube\b", text)
    power_bi = re.search(r"\bpower ?bi\b", text)
    if youtube and power_bi:
        return None
    if power_bi and re.search(r"\b(dashboards?|bảng điều khiển)\b", text):
        return POWER_BI
    if not youtube:
        return None

    # Check comparisons before individual apps: playlist vs channel needs the overview.
    if re.search(r"\b(differ\w*|compar\w*|versus|vs|which app|so sánh|khác nhau)\b", text):
        variants = re.findall(r"\b(channel|live schedule|playlist|kênh|danh sách phát)\b", text)
        if variants and (len(variants) > 1 or text.count("youtube") > 1):
            return YOUTUBE_OVERVIEW
        return None
    if re.search(r"\b(youtube playlists?|danh sách phát (?:trên )?youtube)\b", text):
        return YOUTUBE_PLAYLIST
    if re.search(
        r"\b(channel|playlist|live|captions?|subtitles?|kênh|danh sách phát|trực tiếp|phụ đề)\b",
        text,
    ):
        # Subtitle setup has its own article in the integrations section.
        return None
    if re.search(r"\b(start|end|portion|timestamp|trim|bắt đầu|kết thúc|một đoạn)\b", text):
        return YOUTUBE_PLAYBACK
    if re.search(r"\b(video|short)\b", text) and re.search(
        r"\b(add|insert|display|show|thêm|hiển thị)\b", text
    ):
        return YOUTUBE_SETUP
    return None
