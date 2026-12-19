"""Exercise Gemini File Search with one public, source-labelled article."""

import json
import re
import sys
from hashlib import sha256
from pathlib import Path
from time import monotonic

from google import genai
from google.genai import interactions

from src.config import YOUTUBE_ARTICLE_ID
from src.vector_store import StoreError, find_store, upload_markdown, wait_for_document

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/youtube.md"
PROMPT = ROOT / "prompts/optibot.txt"
STORE_NAME = "amber-index-phase-01"
MODEL = "gemini-3.5-flash-lite"
QUESTION = "How do I add a YouTube video?"
ARTICLE_URL = (
    f"https://support.optisigns.com/hc/en-us/articles/{YOUTUBE_ARTICLE_ID}"
    "-How-to-Use-YouTube-with-OptiSigns"
)


def prepare_sample(client: genai.Client, store: str, *, allow_upload: bool) -> bool:
    """Return True only when this run uploads and successfully indexes the sample."""
    content = SAMPLE.read_bytes()
    if f"Article URL: {ARTICLE_URL}" not in content.decode("utf-8").splitlines():
        raise StoreError("The sample must include the public YouTube guide URL.")
    metadata = {
        "managed_by": "amber-index",
        "article_id": str(YOUTUBE_ARTICLE_ID),
        "content_hash": sha256(content).hexdigest(),
        "source_url": ARTICLE_URL,
        "chunk_index": "1",
        "chunk_count": "1",
    }
    documents = list(client.file_search_stores.documents.list(parent=store))
    if not documents:
        if not allow_upload:
            raise StoreError("The test store is empty. Run --check-provider first.")
        upload_markdown(client, store, SAMPLE, metadata)
        return True

    document = documents[0]
    attributes = {item.key: item.string_value for item in document.custom_metadata or []}
    if len(documents) != 1 or attributes != metadata:
        raise StoreError("Unexpected content in the test store. No documents were changed.")
    wait_for_document(client, document, monotonic() + 90)
    return False


def cited_passages(reply: interactions.Interaction, store: str) -> list[str]:
    """Return retrieved text from the selected store, never the model's generated answer."""
    if reply.status != "completed":
        raise StoreError("Gemini did not complete the request.")
    passages = []
    for step in reply.steps or []:
        if step.type != "model_output":
            continue
        for block in step.content or []:
            if block.type != "text":
                continue
            for citation in block.annotations or []:
                if (
                    citation.type == "file_citation"
                    and citation.document_uri == store
                    and (citation.custom_metadata or {}).get("source_url") == ARTICLE_URL
                    and citation.source
                    and citation.source not in passages
                ):
                    passages.append(citation.source)
    return passages


def verify_answer(answer: str) -> None:
    sources = [line for line in answer.splitlines() if "Article URL:" in line]
    if not 1 <= len(sources) <= 3:
        raise StoreError("The answer needs one to three Article URL lines citing the guide.")
    for line in sources:
        # Check both the displayed URL and the target of any Markdown link.
        urls = re.findall(r"https?://[^\s<>\[\]()]+", line)
        if not urls or any(url.rstrip(".,!") != ARTICLE_URL for url in urls):
            raise StoreError("The answer cites an unexpected article URL.")
    if len(re.findall(r"^\s*(?:[-*+•]|\d+[.)])\s+", answer, re.MULTILINE)) > 5:
        raise StoreError("The answer has more than five steps.")
    steps = re.sub(r"https?://\S+", "", answer)
    if not re.search(
        r"files\s*/\s*assets.*\bapps\b.*youtube.*paste.*(?:url|link).*\bsave\b", steps, re.I | re.S
    ):
        raise StoreError("The answer is missing one or more YouTube setup steps.")


def query_store(client: genai.Client, store: str, question: str) -> tuple[str, list[str]]:
    reply = client.interactions.create(
        model=MODEL,
        input=question,
        system_instruction=PROMPT.read_text(encoding="utf-8").strip(),
        tools=[{"type": "file_search", "file_search_store_names": [store]}],
        store=False,
        timeout=45,
    )
    return reply.output_text or "", cited_passages(reply, store)


def check_provider(api_key: str, studio_query: str | None = None) -> None:
    live_check = studio_query is None
    with genai.Client(
        api_key=api_key,
        http_options={
            "timeout": 45_000,
            "retry_options": {"attempts": 3, "initial_delay": 1, "max_delay": 5},
        },
    ) as client:
        store = find_store(client, STORE_NAME, create=live_check)
        uploaded = prepare_sample(client, store, allow_upload=live_check)
        if live_check:
            print(f"Gemini File Search store: {store}")
            print(
                f"articles=1 files_uploaded={int(uploaded)} files_indexed={int(uploaded)} "
                f"chunks_indexed={int(uploaded)} skipped={int(not uploaded)} active_documents=1"
            )
        if studio_query is not None:
            _, passages = query_store(client, store, studio_query)
            print(json.dumps({"passages": passages}, ensure_ascii=False))
            return

        print(f"\n{QUESTION}\n")
        answer, passages = query_store(client, store, QUESTION)
        if passages and ARTICLE_URL in answer and "Article URL:" not in answer:
            print(
                "Gemini omitted the Article URL label. Retrying the question once.", file=sys.stderr
            )
            answer, passages = query_store(client, store, QUESTION)
        if not passages:
            raise StoreError("No File Search citation from the test store matched the article.")
        print(answer)
        verify_answer(answer)
