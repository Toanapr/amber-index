"""Read-only answers grounded in the same File Search documents as the CLI."""

import re
from dataclasses import dataclass

from src.config import Settings
from src.provider_check import query_store
from src.vector_store import StoreError, active_metadata, collection_store, gemini_client

NO_ANSWER = (
    "I couldn't find an answer in the OptiSigns help articles. "
    "Try asking about a specific app or display setting."
)
URL = re.compile(r"https?://[^\s<>\[\]()]+", re.I)
LINK = re.compile(r"\[([^\]]*)\]\(https?://[^)\n]*\)", re.I)
CITATION = re.compile(r"\[?(?:\*\*)?\bArticle URL\s*:", re.I)
GUIDE = re.compile(r"(https://support\.optisigns\.com/hc/en-us/articles/[1-9][0-9]*)(?:-[^/?#]+)?")
BULLET = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+", re.M)
REFUSAL = re.compile(
    r"\bI (?:could not|couldn't|can't|cannot|was unable to) find\b"
    r"|\bI (?:can|am able to) only (?:assist|answer|help|provide|support)\b"
    r"|\bI (?:am unable to|can't|cannot) (?:assist|answer|fulfill|provide|write)\b"
    r"|\b(?:tôi|mình) chỉ có thể (?:hỗ trợ|trả lời|giúp)\b"
    r"|\b(?:documents|docs|documentation|articles) (?:do not|don't|does not|doesn't) "
    r"(?:cover|mention|include|provide|contain)\b",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ChatAnswer:
    answer: str
    sources: list[str]


def grounded_answer(text: str, passages: dict[str, str]) -> ChatAnswer:
    """Separate display text from links verified against active, complete versions."""
    if not passages or REFUSAL.search(text[:240].replace("’", "'")):
        return ChatAnswer(NO_ANSWER, [])

    verified = list(dict.fromkeys(passages.values()))
    # The guide body often uses Zendesk's ID-only links. Resolve those links
    # only against the passages returned for this question, never all documents.
    aliases = {url: url for url in verified}
    for url in verified:
        if match := GUIDE.fullmatch(url):
            aliases[match[1]] = url
    cited: list[str] = []
    has_reference = False
    lines = []
    for line in text.splitlines():
        links = [url.rstrip(".,!*") for url in URL.findall(line)]
        for link in links:
            source = aliases.get(link)
            if source and source not in cited:
                cited.append(source)
            if CITATION.search(line) or link.startswith("https://support.optisigns.com/"):
                has_reference = True
        # The model sometimes uses a Markdown link instead of a separate source line.
        if links and re.match(
            r"^\s*(?:for more|for (?:a |the )?(?:full|detailed)|see also)", line, re.I
        ):
            continue
        line = CITATION.split(line, maxsplit=1)[0]
        line = LINK.sub(r"\1", line)
        line = re.sub(r"https?://app\.optisigns\.com/?(?=[\s.,!]|$)", "the OptiSigns portal", line)
        line = URL.sub("", line).rstrip()
        if not line or (line.strip(" *-+•[]") and line.strip(" *:").lower() != "sources"):
            lines.append(line)

    answer = "\n".join(lines).strip()
    if not answer or (has_reference and not cited):
        return ChatAnswer(NO_ANSWER, [])
    sources = (cited or verified)[:3]
    if len(BULLET.findall(answer)) > 5:
        answer = "The full instructions are in the linked OptiSigns guide."
    return ChatAnswer(answer, sources)


def answer_question(question: str, settings: Settings) -> ChatAnswer:
    if not settings.api_key:
        raise StoreError("The chat service is not configured.")
    with gemini_client(settings.api_key) as client:
        store = collection_store(client, settings.vector_store_id, create=False)
        inventory = active_metadata(client, store)
        text, passages = query_store(client, store, question, inventory)
    if settings.api_key in text or "fileSearchStores/" in text:
        raise StoreError("The answer contained private configuration.")
    return grounded_answer(text, passages)
