"""Check Gemini answers and return source passages for the AI Studio function."""

import json
import re
import sys
from hashlib import sha256
from pathlib import Path
from time import monotonic

from google import genai
from google.genai import interactions

from src.config import MIN_ARTICLES, YOUTUBE_ARTICLE_ID, Settings
from src.retrieval import select_guide
from src.vector_store import (
    SAMPLE_STORE_NAME,
    StoreError,
    active_metadata,
    collection_store,
    find_store,
    gemini_client,
    upload_markdown,
    wait_for_document,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/youtube.md"
DECLARATION = ROOT / "examples/search_uploaded_docs.json"
PROMPT = ROOT / "prompts/optibot.txt"
STORE_NAME = SAMPLE_STORE_NAME
MODEL = "gemini-3.5-flash-lite"
QUESTION = "How do I add a YouTube video?"
UNRELATED = "How do I bake sourdough bread?"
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


def _verified_reply(
    reply: interactions.Interaction, store: str, inventory: list[dict[str, str]] | None
) -> tuple[str, dict[str, str]]:
    """Keep verified excerpts for AI Studio, but withhold answers mixing in other sources."""
    if reply.status != "completed":
        raise StoreError("Gemini did not complete the request.")
    answer = reply.output_text or ""
    passages = {}
    for step in reply.steps or []:
        if step.type != "model_output":
            continue
        for block in step.content or []:
            if block.type != "text":
                continue
            for citation in block.annotations or []:
                if citation.type != "file_citation":
                    if citation.type in ("url_citation", "place_citation"):
                        answer = ""
                    continue
                fields = citation.custom_metadata or {}
                url = fields.get("source_url")
                text = citation.source or ""
                known = url == ARTICLE_URL if inventory is None else fields in inventory
                if citation.document_uri != store or not known or not url or not text.strip():
                    answer = ""
                    continue
                if inventory is not None:
                    # Gemini sometimes returns a subsection without its original header.
                    label = f"Article URL: {url}"
                    if label not in text:
                        text = f"{label}\n\n{text}"
                passages[text] = url
    return answer, passages


def verify_answer(answer: str, *, retrieved: set[str] | None = None) -> None:
    allowed = {ARTICLE_URL} if retrieved is None else retrieved
    cited = set()
    sources = [line for line in answer.splitlines() if "Article URL:" in line]
    if not 1 <= len(sources) <= 3:
        raise StoreError("The answer needs one to three Article URL lines citing the guide.")
    for line in sources:
        # Check both the displayed URL and the target of any Markdown link.
        urls = re.findall(r"https?://[^\s<>\[\]()]+", line)
        cited.update(url.rstrip(".,!") for url in urls)
        if not urls or not cited <= allowed:
            raise StoreError("The answer cites an unexpected article URL.")
    if ARTICLE_URL not in cited:
        raise StoreError("The answer must cite the single-video guide.")
    if len(re.findall(r"^\s*(?:[-*+•]|\d+[.)])\s+", answer, re.MULTILINE)) > 5:
        raise StoreError("The answer has more than five steps.")
    steps = re.sub(r"https?://\S+", "", answer)
    if not re.search(
        r"files\s*/\s*assets.*\bapps\b.*youtube.*paste.*(?:url|link).*\bsave\b", steps, re.I | re.S
    ):
        raise StoreError("The answer is missing one or more YouTube setup steps.")


def _ask(client: genai.Client, content: str | list[dict], tool: dict) -> interactions.Interaction:
    return client.interactions.create(
        model=MODEL,
        input=content,
        system_instruction=PROMPT.read_text(encoding="utf-8").strip(),
        tools=[tool],
        store=False,
        timeout=45,
    )


def query_store(
    client: genai.Client, store: str, question: str, inventory: list[dict[str, str]] | None
) -> tuple[str, dict[str, str]]:
    tool = {"type": "file_search", "file_search_store_names": [store]}
    if inventory and (guide := select_guide(question)):
        # Never build a provider filter from user input. Older collections can
        # still answer from the overview when a dedicated guide is absent.
        parts = [part for part in inventory if part["article_id"] == str(guide.article_id)]
        if parts:
            inventory = parts
            tool.update(metadata_filter=f'article_id="{guide.article_id}"', top_k=8)
            question = f"{question}\n\nSearch guidance: {guide.guidance}"
    return _verified_reply(_ask(client, question, tool), store, inventory)


def _function_result(passages: dict[str, str]) -> str:
    return json.dumps({"passages": list(passages)}, ensure_ascii=False)


def _studio_demo(
    client: genai.Client, store: str, inventory: list[dict[str, str]]
) -> tuple[str, dict[str, str]]:
    """Reproduce the Playground's manual function response with stateless API calls."""
    (tool,) = json.loads(DECLARATION.read_text(encoding="utf-8"))
    # The Playground uses uppercase types. The Interactions API uses JSON Schema.
    tool["type"] = "function"
    params = tool["parameters"]
    params["type"] = params["type"].lower()
    query_schema = params["properties"]["query"]
    query_schema["type"] = query_schema["type"].lower()
    question = {"type": "user_input", "content": [{"type": "text", "text": QUESTION}]}
    first = _ask(client, [question], tool)
    calls = [step for step in first.steps or [] if step.type == "function_call"]
    if len(calls) != 1 or calls[0].name != tool["name"] or not calls[0].id:
        raise StoreError("Expected one search_uploaded_docs function call.")
    call = calls[0]
    query = (call.arguments or {}).get("query")
    if not isinstance(query, str) or (
        query.strip().removesuffix("?").casefold() != QUESTION.removesuffix("?").casefold()
    ):
        raise StoreError("The search function did not request the YouTube question.")
    _, passages = query_store(client, store, query, inventory)
    if ARTICLE_URL not in passages.values():
        raise StoreError("No matching File Search citation for the single-video guide.")
    result = {
        "type": "function_result",
        "name": call.name,
        "call_id": call.id,
        "result": [{"type": "text", "text": _function_result(passages)}],
    }
    history = [question, *(step.model_dump() for step in first.steps), result]
    final = _ask(client, history, tool)
    if final.status != "completed":
        raise StoreError("Gemini did not complete the function response.")
    return final.output_text or "", passages


def _query_or_demo(
    client: genai.Client,
    store: str,
    question: str | None,
    inventory: list[dict[str, str]] | None = None,
) -> None:
    if question is not None:
        _, passages = query_store(client, store, question, inventory)
        print(_function_result(passages))
        return

    print(f"\n{QUESTION}\n")

    def demo() -> tuple[str, dict[str, str]]:
        if inventory is None:
            return query_store(client, store, QUESTION, None)
        return _studio_demo(client, store, inventory)

    answer, passages = demo()
    if passages and ARTICLE_URL in answer and "Article URL:" not in answer:
        print("Gemini omitted the Article URL label. Retrying the question once.", file=sys.stderr)
        answer, passages = demo()
    if ARTICLE_URL not in passages.values():
        raise StoreError("No matching File Search citation for the single-video guide.")
    print(answer)
    verify_answer(answer, retrieved=set(passages.values()))


def check_provider(api_key: str, sample_query: str | None = None) -> None:
    live_check = sample_query is None
    with gemini_client(api_key) as client:
        store = find_store(client, STORE_NAME, create=live_check)
        uploaded = prepare_sample(client, store, allow_upload=live_check)
        if live_check:
            print(f"Gemini File Search store: {store}")
            print(
                f"articles=1 files_uploaded={int(uploaded)} files_indexed={int(uploaded)} "
                f"chunks_indexed={int(uploaded)} skipped={int(not uploaded)} active_documents=1"
            )
        _query_or_demo(client, store, sample_query)


def verify_refusal(answer: str, passages: dict[str, str]) -> None:
    """Catch common failures on the fixed sourdough question, including uncited recipes."""
    refusal = re.search(
        r"\b(?:cannot|can['’]t|do(?: not|n['’]t)|does(?: not|n['’]t)|unable to|"
        r"can only|only (?:answer|assist|cover|help|provide|support)|no information|"
        r"not (?:cover|contain|include|provide|available)|outside (?:the|my))\b",
        answer,
        re.I,
    )
    advice = re.search(
        r"Article URL:|https?://|^\s*(?:[-*+•]|\d+[.)])\s+|"
        r"\b(?:flour|knead(?:ing)?|yeast|oven|preheat|mix the|bake for|minutes)\b",
        answer,
        re.I | re.M,
    )
    if passages or not refusal or advice:
        raise StoreError("The unrelated question needs a refusal without advice or citations.")


def check_index(settings: Settings, studio_query: str | None) -> None:
    """Read the full store without creating a store, uploading or modifying a document."""
    with gemini_client(settings.api_key) as client:
        store = collection_store(client, settings.vector_store_id, create=False)
        inventory = active_metadata(client, store)
        if studio_query is None:
            articles = {fields["article_id"] for fields in inventory}
            if len(articles) < MIN_ARTICLES or str(YOUTUBE_ARTICLE_ID) not in articles:
                raise StoreError("The full collection is missing required articles.")
            print(f"articles={len(articles)} active_parts={len(inventory)}")
        _query_or_demo(client, store, studio_query, inventory)
        if studio_query is not None:
            return
        print(f"\n{UNRELATED}\n")
        answer, passages = query_store(client, store, UNRELATED, inventory)
        print(answer)
        verify_refusal(answer, passages)
