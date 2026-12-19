"""Split complete Markdown articles into independently citable upload files."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import tiktoken
from markdown_it import MarkdownIt

from src.config import MIN_ARTICLES, SECTION_IDS, YOUTUBE_ARTICLE_ID
from src.markdown import article_filename, convert_article
from src.scraper import Article, load_snapshot

MAX_TOKENS = 800
OVERLAP = 100
PARSER = MarkdownIt("commonmark").enable("table")


class ChunkError(ValueError):
    """An article is missing, stale or cannot be split safely."""


def token_count(text: str) -> int:
    return len(tiktoken.get_encoding("cl100k_base").encode_ordinary(text))


@dataclass(frozen=True, slots=True)
class ArticleParts:
    article_id: int
    source_url: str
    content_hash: str
    parts: tuple[str, ...]

    def metadata(self, index: int) -> dict[str, str]:
        if not 1 <= index <= len(self.parts):
            raise ValueError("Part index must be between 1 and the number of parts.")
        return {
            "managed_by": "amber-index",
            "article_id": str(self.article_id),
            "content_hash": self.content_hash,
            "chunk_index": str(index),
            "chunk_count": str(len(self.parts)),
            "source_url": self.source_url,
            "part_hash": sha256(self.parts[index - 1].encode()).hexdigest(),
        }


@dataclass(frozen=True, slots=True)
class Block:
    kind: str
    text: str


def _sections(body: str) -> Iterator[tuple[list[str], list[Block]]]:
    """Use source line ranges so fenced headings and nested lists stay in their blocks."""
    lines = body.split("\n")
    headings: list[tuple[int, str]] = []
    blocks: list[Block] = []
    for token in PARSER.parse(body):
        if token.level or not token.map or token.type == "hr":
            continue
        start, stop = token.map
        text = "\n".join(lines[start:stop]).strip("\n")
        if token.type == "heading_open":
            level = int(token.tag[1:])
            # A titled section can contain just a heading before its next sibling.
            if blocks or (headings and headings[-1][0] >= level and headings[-1][1].strip("# ")):
                yield [title for _, title in headings], blocks
                blocks = []
            headings = [(n, h) for n, h in headings if n < level]
            headings.append((level, text))
        elif text:
            blocks.append(Block(token.type, text))
    if blocks or headings:
        yield [title for _, title in headings], blocks


def _split_text(text: str, fits: Callable[[str], bool]) -> Iterator[str]:
    """Split a single oversized line on words, falling back to Unicode characters."""
    while text and not fits(text):
        low, high = 0, len(text)
        while low + 1 < high:
            middle = (low + high) // 2
            if fits(text[:middle]):
                low = middle
            else:
                high = middle
        if low == 0:
            raise ChunkError("The title, URL or section context leaves no room for content.")
        cut = text.rfind(" ", low // 2, low) + 1 or low
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def _split_block(block: Block, fits: Callable[[str], bool]) -> Iterator[str]:
    """Prefer whole rows and lines. Repeat table headers and close each code fence."""
    if fits(block.text):
        yield block.text
        return
    lines = block.text.split("\n")
    prefix = suffix = ""
    if block.kind == "table_open":
        prefix = "\n".join(lines[:2]) + "\n"
        lines = lines[2:]
    elif block.kind == "fence":
        prefix = lines[0] + "\n"
        suffix = "\n" + lines[-1]
        lines = lines[1:-1]
    if not lines or not fits(prefix + suffix):
        raise ChunkError("Table header or code fence exceeds the available token budget.")

    def line_fits(value: str) -> bool:
        return fits(prefix + value + suffix)

    current: list[str] = []
    for line in lines:
        if current and not line_fits("\n".join([*current, line])):
            yield prefix + "\n".join(current) + suffix
            current = []
        if not line_fits(line):
            if block.kind == "table_open":
                raise ChunkError("A single table row exceeds the available token budget.")
            for piece in _split_text(line, line_fits):
                yield prefix + piece + suffix
        else:
            current.append(line)
    if current:
        yield prefix + "\n".join(current) + suffix


def _long_section(context: str, blocks: list[Block], limit: int, overlap: int) -> Iterator[str]:
    def fits(body: str) -> bool:
        return token_count(context + "\n\n" + body + "\n") <= limit

    current: list[str] = []
    for block in blocks:
        for piece in _split_block(block, fits):
            if current and not fits("\n\n".join([*current, piece])):
                yield context + "\n\n" + "\n\n".join(current) + "\n"
                # Carry only complete trailing blocks that fit with the next block.
                tail: list[str] = []
                for prior in reversed(current):
                    candidate = "\n\n".join([prior, *tail])
                    if token_count(candidate) > overlap or not fits(candidate + "\n\n" + piece):
                        break
                    tail.insert(0, prior)
                current = tail
            current.append(piece)
    if current:
        yield context + "\n\n" + "\n\n".join(current) + "\n"


def split_markdown(
    markdown: str, *, limit: int = MAX_TOKENS, overlap: int = OVERLAP
) -> tuple[str, ...]:
    """Pack neighboring sections, counting every repeated heading and source line."""
    if not 0 <= overlap < limit:
        raise ChunkError("Overlap must be nonnegative and smaller than the token limit.")
    match = re.match(r"(# [^\n]+\n\nArticle URL: https://\S+)\n\n(.+)", markdown, re.S)
    if not match:
        raise ChunkError("Expected an H1, Article URL and body.")
    header, body = match.groups()
    parts: list[str] = []
    previous: list[str] = []
    for headings, blocks in _sections(body):
        context = "\n\n".join([header, *headings])
        if token_count(context + "\n") >= limit:
            raise ChunkError("The title, URL and section headings exceed the token budget.")
        content = [block.text for block in blocks]
        section = "\n\n".join([context, *content]) + "\n"
        # When packing sibling sections, the common ancestors are already present.
        shared = 0
        for left, right in zip(previous, headings, strict=False):
            if left != right:
                break
            shared += 1
        if headings:
            shared = min(shared, len(headings) - 1)
        extra = "\n\n".join([*headings[shared:], *content]) + "\n"
        if parts and token_count(parts[-1] + "\n" + extra) <= limit:
            parts[-1] += "\n" + extra
        elif token_count(section) <= limit:
            parts.append(section)
        else:
            parts.extend(_long_section(context, blocks, limit, overlap))
        previous = headings
    if not parts or any(token_count(part) > limit for part in parts):
        raise ChunkError("No valid bounded parts were produced.")
    return tuple(parts)


def prepare_article(article: Article, markdown: str) -> ArticleParts:
    """Use the full normalized file for identity across different part boundaries."""
    return ArticleParts(
        article.id,
        article.html_url,
        sha256(markdown.encode("utf-8")).hexdigest(),
        split_markdown(markdown),
    )


def prepare_index(directory: Path) -> list[ArticleParts]:
    """Validate all inputs before authorizing the first provider write."""
    articles = load_snapshot(directory / "zendesk.json")
    if (
        len(articles) < MIN_ARTICLES
        or YOUTUBE_ARTICLE_ID not in {a.id for a in articles}
        or set(SECTION_IDS) != {a.section_id for a in articles}
    ):
        raise ChunkError("Incomplete snapshot. Run --collect and --convert again.")
    prepared = []
    for article in articles:
        path = directory / article_filename(article)
        if path.is_symlink() or not path.is_file():
            raise ChunkError(f"Missing or stale Markdown for article {article.id}. Run --convert.")
        markdown = convert_article(article)
        if path.read_bytes() != markdown.encode("utf-8"):
            raise ChunkError(f"Stale Markdown for article {article.id}. Run --convert.")
        prepared.append(prepare_article(article, markdown))
    return prepared
