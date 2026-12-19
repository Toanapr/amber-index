"""Publish a validated batch and verify every active position against Gemini."""

import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from google import genai
from google.genai import types

from src.chunker import ArticleParts
from src.vector_store import (
    StoreError,
    document_metadata,
    finish_upload,
    list_documents,
    start_upload,
    wait_for_document,
)


@dataclass(slots=True)
class IndexReport:
    fetched: int
    planned_parts: int
    added: int = 0
    skipped: int = 0
    failed: int = 0
    files_uploaded: int = 0
    files_indexed: int = 0
    chunks_indexed: int = 0
    active_parts: int = 0
    inventory_verified: bool = True


def _positions(
    documents: list[types.Document], articles: list[ArticleParts]
) -> dict[tuple[int, int], types.Document]:
    """Check the entire inventory before uploading or counting any article."""
    expected = {article.article_id: article for article in articles}
    positions = {}
    for doc in documents:
        fields = document_metadata(doc)
        article_id, index = int(fields["article_id"]), int(fields["chunk_index"])
        article = expected.get(article_id)
        if not article or doc.state == types.DocumentState.STATE_FAILED:
            continue
        if index > len(article.parts) or fields != article.metadata(index):
            raise StoreError(
                f"Version conflict for article {article_id}. Existing files preserved."
            )
        if (article_id, index) in positions:
            raise StoreError(f"Duplicate document for article {article_id}, part {index}.")
        positions[article_id, index] = doc
    return positions


def _ensure_part(
    client: genai.Client,
    store: str,
    directory: Path,
    article: ArticleParts,
    index: int,
    existing: types.Document | None,
    report: IndexReport,
) -> None:
    if existing and existing.state == types.DocumentState.STATE_ACTIVE:
        return
    fields = article.metadata(index)
    if existing:
        document = wait_for_document(client, existing, monotonic() + 90)
    else:
        path = directory / f"{article.article_id}-{article.content_hash[:12]}-{index:03d}.md"
        path.write_bytes(article.parts[index - 1].encode("utf-8"))
        operation = start_upload(client, store, path, fields)
        if not operation.error:
            report.files_uploaded += 1
        document = finish_upload(client, store, operation)
    if (
        not document.name
        or not document.name.startswith(f"{store}/documents/")
        or document_metadata(document) != fields
    ):
        raise StoreError("Active document does not match the submitted part.")


def _summarize(
    report: IndexReport,
    articles: list[ArticleParts],
    before: set[tuple[int, int]],
    active: set[tuple[int, int]],
) -> IndexReport:
    report.active_parts = len(active)
    report.files_indexed = report.chunks_indexed = len(active - before)
    for article in articles:
        keys = {(article.article_id, i) for i in range(1, len(article.parts) + 1)}
        if not keys <= active:
            report.failed += 1
            print(f"article={article.article_id} incomplete", file=sys.stderr)
        elif keys <= before:
            report.skipped += 1
        else:
            report.added += 1
    return report


def index_articles(client: genai.Client, store: str, articles: list[ArticleParts]) -> IndexReport:
    """Resume a first import without replaying successful or uncertain writes."""
    report = IndexReport(len(articles), sum(len(a.parts) for a in articles))
    before = _positions(list_documents(client, store), articles)
    ready = {key for key, doc in before.items() if doc.state == types.DocumentState.STATE_ACTIVE}
    if len(ready) == report.planned_parts:
        return _summarize(report, articles, ready, ready)

    observed = ready.copy()
    with TemporaryDirectory() as directory:
        for number, article in enumerate(articles, 1):
            for index in range(1, len(article.parts) + 1):
                try:
                    _ensure_part(
                        client,
                        store,
                        Path(directory),
                        article,
                        index,
                        before.get((article.article_id, index)),
                        report,
                    )
                    observed.add((article.article_id, index))
                except Exception as exc:
                    # Responses and signed upload URLs can contain credentials.
                    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                    reason = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
                    print(
                        f"article={article.article_id} part={index} error={reason}", file=sys.stderr
                    )
                    if code in (401, 403, 429):
                        report.inventory_verified = False
                        return _summarize(report, articles, ready, observed)
                    break
            if number % 5 == 0 or number == len(articles):
                print(
                    f"processed={number}/{len(articles)} files_uploaded={report.files_uploaded} "
                    f"files_indexed={len(observed - ready)}",
                    file=sys.stderr,
                    flush=True,
                )

    # A successful upload response alone does not establish complete indexing.
    try:
        after = _positions(list_documents(client, store), articles)
    except Exception as exc:
        # Preserve per-document confirmations, but never report success on a partial listing.
        report.inventory_verified = False
        print(f"Final inventory check failed ({type(exc).__name__}).", file=sys.stderr)
        return _summarize(report, articles, ready, observed)
    active = {key for key, doc in after.items() if doc.state == types.DocumentState.STATE_ACTIVE}
    return _summarize(report, articles, ready, active)
