"""Collect complete, public English articles from the OptiSigns Help Center."""

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

import httpx
from bs4 import BeautifulSoup

from src.config import MIN_ARTICLES, SECTION_IDS, YOUTUBE_ARTICLE_ID

ORIGIN = "https://support.optisigns.com"
MAX_ATTEMPTS = 3
MAX_RETRY_DELAY = 60


class CollectionError(RuntimeError):
    """A complete collection could not be verified."""


@dataclass(frozen=True, slots=True)
class Article:
    id: int
    title: str
    body: str
    html_url: str
    updated_at: str
    section_id: int


@dataclass(frozen=True, slots=True)
class Collection:
    articles: list[Article]
    pages: int
    filtered: int
    duplicates: int

    def save(self, path: Path) -> None:
        """Replace the snapshot only after all records have been written."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as directory:
            pending = Path(directory) / path.name
            with pending.open("w", encoding="utf-8") as stream:
                json.dump([asdict(a) for a in self.articles], stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            pending.replace(path)


def _request(client: httpx.Client, url: httpx.URL) -> httpx.Response:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        delay = 2 ** (attempt - 1)
        try:
            response = client.get(url)
        except httpx.RequestError as exc:
            reason = type(exc).__name__
        else:
            status = response.status_code
            if status == 200:
                return response
            reason = f"HTTP {status}"
            if status != 429 and not response.is_server_error:
                raise CollectionError(reason)
            # Zendesk reports Retry-After in seconds. Never retry sooner than requested.
            retry_after = response.headers.get("Retry-After", "").strip()
            if retry_after:
                try:
                    delay = int(retry_after)
                except ValueError as exc:
                    raise CollectionError(f"{reason}, invalid Retry-After") from exc
                if not 0 <= delay <= MAX_RETRY_DELAY:
                    raise CollectionError(f"{reason}, Retry-After outside 0–{MAX_RETRY_DELAY}s")
        if attempt < MAX_ATTEMPTS:
            sleep(delay)
    raise CollectionError(f"{reason} after {MAX_ATTEMPTS} attempts")


def _page(
    response: httpx.Response, endpoint: str, cursors: set[str]
) -> tuple[list[dict], httpx.URL | None]:
    try:
        data = response.json()
    except ValueError as exc:
        raise CollectionError("invalid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("articles"), list):
        raise CollectionError("missing article list")
    meta = data.get("meta")
    if not isinstance(meta, dict) or not isinstance(meta.get("has_more"), bool):
        raise CollectionError("missing or invalid meta.has_more")
    rows = data["articles"]
    if not meta["has_more"]:
        # An exact multiple of the page size can produce an empty final page.
        return rows, None
    if not rows:
        raise CollectionError("empty page with meta.has_more set")
    links = data.get("links")
    if not isinstance(links, dict) or not isinstance(links.get("next"), str):
        raise CollectionError("missing links.next")
    try:
        following = httpx.URL(links["next"])
    except httpx.InvalidURL as exc:
        raise CollectionError("invalid links.next") from exc
    # Zendesk may drop the .json suffix. Never follow a link outside this section.
    if str(following.copy_with(query=None)) not in (endpoint, endpoint + ".json"):
        raise CollectionError("links.next points outside the requested section")
    cursor = following.params.get("page[after]")
    if not cursor or cursor in cursors:
        raise CollectionError("missing or repeated pagination cursor")
    cursors.add(cursor)
    return rows, following


def _article(row: dict, section_id: int) -> Article | None:
    if not isinstance(row, dict) or not isinstance(row.get("draft"), bool):
        raise CollectionError("invalid article or missing draft status")
    if not isinstance(row.get("locale"), str) or not row["locale"]:
        raise CollectionError("missing article locale")
    if row["draft"] or row["locale"].lower() != "en-us":
        return None
    return _record(row, section_id)


def _record(row: dict, section_id: int) -> Article | None:
    """Validate the six fields shared by the live response and saved snapshot."""
    if "body" not in row:
        raise CollectionError("missing article body")
    body = row["body"]
    if body is None:
        return None
    if not isinstance(body, str):
        raise CollectionError("invalid article body")
    html = BeautifulSoup(body, "html.parser")
    if not html.get_text(strip=True) and not html.find("img", alt=re.compile(r"\S")):
        return None

    article_id = row.get("id")
    if type(article_id) is not int or article_id <= 0 or row.get("section_id") != section_id:
        raise CollectionError("invalid article ID or section")
    title, url, updated = row.get("title"), row.get("html_url"), row.get("updated_at")
    if not all(isinstance(s, str) and s.strip() for s in (title, url, updated)):
        raise CollectionError(f"article {article_id} is missing required metadata")
    public_url = re.escape(f"{ORIGIN}/hc/en-us/articles/{article_id}")
    if not re.fullmatch(public_url + r"(?:-[^\s/?#]+)?", url):
        raise CollectionError(f"article {article_id} has an invalid public URL")
    try:
        if datetime.fromisoformat(updated).tzinfo is None:
            raise ValueError
    except ValueError as exc:
        raise CollectionError(f"article {article_id} has invalid updated_at") from exc
    return Article(article_id, title, body, url, updated, section_id)


def load_snapshot(path: Path) -> list[Article]:
    """Read a local collection without fetching or silently dropping any records."""
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise CollectionError("invalid JSON in the Zendesk snapshot") from exc
    if not isinstance(rows, list) or not rows:
        raise CollectionError("expected a nonempty list of Zendesk articles")
    articles: dict[int, Article] = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.get("section_id") not in SECTION_IDS:
            raise CollectionError(f"invalid section in snapshot record {index}")
        article = _record(row, row["section_id"])
        if not article or article.id in articles:
            raise CollectionError(f"empty or duplicate article in snapshot record {index}")
        articles[article.id] = article
    return list(articles.values())


def _read_section(
    client: httpx.Client, section_id: int, page_size: int
) -> tuple[list[Article], int, int]:
    endpoint = f"{ORIGIN}/api/v2/help_center/en-us/sections/{section_id}/articles"
    url: httpx.URL | None = httpx.URL(endpoint + ".json", params={"page[size]": page_size})
    cursors: set[str] = set()
    articles = []
    page = filtered = 0
    try:
        while url is not None:
            page += 1
            rows, url = _page(_request(client, url), endpoint, cursors)
            for row in rows:
                article = _article(row, section_id)
                if article is None:
                    filtered += 1
                else:
                    articles.append(article)
        if not articles:
            raise CollectionError("no eligible articles")
    except CollectionError as exc:
        raise CollectionError(f"section={section_id} page={page}: {exc}") from exc
    return articles, page, filtered


def collect_articles(*, page_size: int = 100) -> Collection:
    """Scan every configured section and return one record per ID in stable order."""
    if not 1 <= page_size <= 100:
        raise ValueError("page size must be between 1 and 100")
    by_id: dict[int, Article] = {}
    pages = filtered = eligible = 0
    with httpx.Client(
        timeout=httpx.Timeout(15, connect=5), headers={"Accept": "application/json"}
    ) as client:
        for section_id in SECTION_IDS:
            articles, page_count, excluded = _read_section(client, section_id, page_size)
            pages += page_count
            filtered += excluded
            eligible += len(articles)
            for article in articles:
                previous = by_id.get(article.id)
                if previous:
                    last_update = datetime.fromisoformat(previous.updated_at)
                    if datetime.fromisoformat(article.updated_at) <= last_update:
                        continue
                by_id[article.id] = article

    if len(by_id) < MIN_ARTICLES:
        raise CollectionError(f"found {len(by_id)} distinct articles, need at least {MIN_ARTICLES}")
    if YOUTUBE_ARTICLE_ID not in by_id:
        raise CollectionError(f"missing YouTube article {YOUTUBE_ARTICLE_ID}")
    ordered = [by_id[key] for key in sorted(by_id)]
    return Collection(ordered, pages, filtered, eligible - len(ordered))
