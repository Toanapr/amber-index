"""Turn Zendesk article bodies into stable, source-labelled Markdown."""

import json
import logging
import re
import unicodedata
from collections.abc import Iterable
from hashlib import sha256
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from bs4 import BeautifulSoup, Comment
from markdownify import MarkdownConverter

from src.scraper import Article

HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
CLUTTER = (
    "nav, menu, script, style, noscript, template, iframe, [hidden], "
    '[role="navigation"], [role="menu"], [aria-hidden="true"], '
    ".navigation, .navbar, .menu, .ad, .ads, .advertisement, .ad-banner, [data-ad]"
)
NOTICE = re.compile(r"^(?:tip|note|important(?: note)?|warning|use case|how the app works)\b", re.I)
LOGGER = logging.getLogger(__name__)


class ConversionError(RuntimeError):
    """An article cannot be represented as a usable Markdown file."""


def _clean(soup: BeautifulSoup) -> None:
    for element in soup.select(CLUTTER):
        element.decompose()
    for link in soup.select('a[href^="mailto:"]'):
        # Drop the recurring marketing sign-off, keeping support links in instructions.
        block = link.find_parent(["p", "div"])
        if block and block.get_text(strip=True).startswith(
            (
                "OptiSigns is the leader in",
                "OptiSigns is a leader in",
                "If you have any additional questions,",
                "If you have feedback on how to make",
            )
        ):
            previous = block.find_previous_sibling()
            if previous and re.fullmatch(r"That['’]s all!", previous.get_text(strip=True), re.I):
                previous.decompose()
            block.decompose()

    for link in soup.select("a[href]"):
        if re.match(r"^(?!https?:|mailto:|tel:)[a-z][a-z0-9+.-]*:", link["href"].strip(), re.I):
            del link["href"]
    for text in soup.find_all(string=re.compile(r"[\xa0\u200b]")):
        if not isinstance(text, Comment) and not text.find_parent(["pre", "code"]):
            text.replace_with(text.replace("\xa0", " ").replace("\u200b", ""))
    for br in soup.select("pre br"):
        br.replace_with("\n")
    for tag in soup.select("strong, b, em, i"):
        value = tag.get_text(strip=True)
        if (
            not re.search(r"\w", value)
            or tag.parent.name in HEADINGS
            or re.fullmatch(r"https?://\S+", value)
        ):
            tag.unwrap()


def _describe_images(soup: BeautifulSoup) -> None:
    for image in soup.select("img"):
        alt = " ".join(image.get("alt", "").split())
        if not alt or re.search(r"\.(?:png|jpe?g|gif|webp|svg)$", alt, re.I):
            image.decompose()
        elif image.parent.name in ("p", "figure", "div", "li"):
            caption = soup.new_tag("em")
            caption.string = f"Image: {alt}"
            if image.next_sibling and image.next_sibling.get_text(strip=True):
                image.insert_after(soup.new_tag("br"))
            image.replace_with(caption)
        else:
            image.replace_with(alt)


def _fence_embed_examples(soup: BeautifulSoup) -> None:
    """Zendesk sometimes stores an escaped HTML example split by rich-text spans."""
    for start in soup.find_all(string=re.compile(r"^\s*<iframe\b", re.I)):
        if start.find_parent(["code", "pre"]):
            continue
        parts = [start]
        for sibling in start.next_siblings:
            if sibling.name == "br" or parts[-1].get_text().rstrip().endswith("</iframe>"):
                break
            parts.append(sibling)
        example = "".join(part.get_text() for part in parts)
        if example.rstrip().endswith("</iframe>"):
            block = soup.new_tag("pre", attrs={"class": ["language-html"]})
            block.string = example
            start.replace_with(block)
            for part in parts[1:]:
                part.extract()


def _convert_notices(soup: BeautifulSoup) -> None:
    for table in soup.select("table"):
        if not table.get_text(strip=True):
            table.decompose()
            continue
        rows = table.select("tr")
        cells = table.select("th, td")
        if not rows or len(rows) != len(cells) or len(rows) > 2:
            continue
        label = cells[0].get_text(" ", strip=True)
        if not NOTICE.match(label):
            if len(cells) == 1 and cells[0].name == "td":
                paragraph = soup.new_tag("div")
                paragraph.extend(list(cells[0].contents))
                table.replace_with(paragraph)
            continue
        quote = soup.new_tag("blockquote")
        if len(cells) == 2:
            heading = soup.new_tag("strong")
            heading.string = label
            quote.append(heading)
        content = soup.new_tag("div")
        content.extend(list(cells[-1].contents))
        quote.append(content)
        table.replace_with(quote)


def _heading_links(soup: BeautifulSoup, article: Article) -> None:
    """Resolve Zendesk IDs and separate named anchors to Markdown heading fragments."""
    used: set[str] = set()
    targets: dict[str, str] = {}

    def slug(text: str) -> str:
        base = re.sub(r"[^\w -]", "", " ".join(text.lower().split())).replace(" ", "-")
        name = base
        suffix = 0
        while name in used:
            suffix += 1
            name = f"{base}-{suffix}"
        used.add(name)
        return name

    slug(article.title)
    for heading in soup.find_all(HEADINGS):
        name = slug(heading.get_text())
        anchors = [heading, *heading.select("a[name], [id]")]
        previous = heading.find_previous_sibling()
        if previous and not previous.get_text(strip=True):
            anchors.extend([previous, *previous.select("a[name], [id]")])
        for anchor in anchors:
            for key in ("id", "name"):
                if anchor.get(key):
                    targets.setdefault(anchor[key], name)

    for node in soup.select("[data-anchor]"):
        del node["data-anchor"]
    for link in soup.select('a[href^="#"]'):
        fragment = unquote(link["href"][1:])
        if fragment in targets:
            link["href"] = "#" + targets[fragment]
        elif fragment and fragment not in used:
            target = soup.find(id=fragment) or soup.find("a", attrs={"name": fragment})
            if target:
                target["data-anchor"] = fragment
            else:
                # Preserve the label without inventing a destination for a broken source link.
                LOGGER.warning(
                    "Article %d: missing target %r, kept link text", article.id, fragment
                )
                del link["href"]


def _backticks(code: str, minimum: int) -> str:
    longest = max(map(len, re.findall("`+", code)), default=0)
    return "`" * max(minimum, longest + 1)


class _Converter(MarkdownConverter):
    def escape(self, text, parent_tags):
        # Literal placeholders such as <your organization> must stay visible.
        return super().escape(text.replace("<", "&lt;").replace(">", "&gt;"), parent_tags)

    def process_tag(self, node, parent_tags=None):
        markdown = super().process_tag(node, parent_tags)
        if node.get("data-anchor"):
            return f'<a id="{escape(node["data-anchor"])}"></a>' + markdown
        return markdown

    def convert_p(self, el, text, parent_tags):
        # Keep manually numbered paragraphs distinct from actual ordered lists.
        text = re.sub(r"^(\d{1,9})([.)])(?=\s)", r"\1\\\2", text)
        return super().convert_p(el, text, parent_tags)

    def convert_a(self, el, text, parent_tags):
        if re.search(r"[\s()]", el.get("href", "")):
            el["href"] = "<" + el["href"].strip() + ">"
        return super().convert_a(el, text, parent_tags)

    def convert_pre(self, el, text, parent_tags):
        # Use the original text, including spaces and line breaks inside nested tags.
        code = el.get_text()
        fence = _backticks(code, 3)
        language = ""
        for css_class in (el.find("code") or el).get("class", []):
            match = re.fullmatch(r"language-([\w.+-]+)", css_class)
            if match and match[1] != "auto":
                language = match[1]
                break
        if not code.endswith("\n"):
            code += "\n"
        return f"\n\n{fence}{language}\n{code}{fence}\n\n"

    def convert_code(self, el, text, parent_tags):
        code = el.get_text()
        if not code or "_noformat" in parent_tags:
            return code
        ticks = _backticks(code, 1)
        # CommonMark removes a single padding space on each side of a code span.
        if (
            code.startswith("`")
            or code.endswith("`")
            or (code.startswith(" ") and code.endswith(" ") and code.strip())
        ):
            code = f" {code} "
        return f"{ticks}{code}{ticks}"

    def convert_td(self, el, text, parent_tags):
        return super().convert_td(el, text.replace("|", r"\|"), parent_tags)

    convert_th = convert_td


def convert_article(article: Article) -> str:
    """Include the public citation verbatim and keep crawl metadata out of the text."""
    soup = BeautifulSoup(article.body.replace("\r\n", "\n").replace("\r", "\n"), "html.parser")
    _clean(soup)
    _describe_images(soup)
    _fence_embed_examples(soup)
    _convert_notices(soup)
    # Empty Zendesk headings can still be link targets. Keep their anchors
    # without emitting a heading or shifting the levels of real sections.
    for heading in soup.find_all(HEADINGS):
        if all(c.isspace() or unicodedata.category(c) == "Cf" for c in heading.get_text()):
            heading.name = "span"
            for space in heading.find_all(string=True):
                space.extract()
            for br in heading.select("br"):
                br.decompose()
    title = " ".join(article.title.split())
    if soup.h1 and " ".join(soup.h1.get_text().split()) == title:
        soup.h1.decompose()
    if soup.h1:
        # Reserve the file's only H1 for the source title.
        for heading in soup.find_all(HEADINGS):
            heading.name = f"h{min(6, int(heading.name[1]) + 1)}"
    _heading_links(soup, article)
    converter = _Converter(
        heading_style="ATX",
        bullets="-",
        autolinks=False,
        table_infer_header=True,
        escape_underscores=False,
    )
    body = converter.convert_soup(soup).strip()
    if not body:
        raise ConversionError(f"article {article.id} has no content after cleaning")
    title = converter.escape(title, set())
    return f"# {title}\n\nArticle URL: {article.html_url}\n\n{body}\n"


def article_filename(article: Article) -> str:
    title = unicodedata.normalize("NFKD", article.title).encode("ascii", "ignore").decode()
    slug = re.sub("[^a-z0-9]+", "-", title.lower()).strip("-")[:80].rstrip("-")
    return f"{article.id}-{slug or 'article'}.md"


def write_articles(articles: list[Article], directory: Path) -> list[Path]:
    """Finish converting the batch before replacing any complete local files."""
    return write_markdown(((article, convert_article(article)) for article in articles), directory)


def write_markdown(records: Iterable[tuple[Article, str]], directory: Path) -> list[Path]:
    """Stage the same normalized text that the daily job uses for versioning."""
    directory.mkdir(parents=True, exist_ok=True)
    # Use local hashes only to recognize our own old filenames after a title change.
    manifest = directory / ".markdown-files.json"
    try:
        previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    except ValueError as exc:
        raise ConversionError("invalid local Markdown file list") from exc
    if not isinstance(previous, dict):
        raise ConversionError("invalid local Markdown file list")
    current = {}
    paths = {}
    with TemporaryDirectory(dir=directory) as pending:
        for article, markdown in records:
            if article.id in paths:
                raise ConversionError(f"duplicate article {article.id}")
            path = directory / article_filename(article)
            content = markdown.encode("utf-8")
            (Path(pending) / path.name).write_bytes(content)
            current[path.name] = sha256(content).hexdigest()
            paths[article.id] = path
        staged_manifest = Path(pending) / manifest.name
        staged_manifest.write_text(json.dumps(current, sort_keys=True) + "\n", encoding="utf-8")
        for path in paths.values():
            (Path(pending) / path.name).replace(path)
        for old in directory.glob("*.md"):
            if old.name in current or old.name not in previous or old.is_symlink():
                continue
            prefix = old.name.partition("-")[0]
            if prefix.isdecimal() and int(prefix) in paths and old.is_file():
                if sha256(old.read_bytes()).hexdigest() == previous[old.name]:
                    old.unlink()
        staged_manifest.replace(manifest)
    return list(paths.values())
