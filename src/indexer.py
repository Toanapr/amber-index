"""Publish a validated batch and verify every active position against Gemini."""

import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from google import genai

from src.chunker import ArticleParts
from src.sync import StoredPart, StoreError, SyncPlan, plan_sync
from src.vector_store import (
    delete_document,
    finish_upload,
    is_invalid_api_key,
    read_inventory,
    resume_upload,
    start_upload,
    stored_part,
)


@dataclass(slots=True)
class IndexReport:
    fetched: int
    planned_parts: int
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    files_uploaded: int = 0
    files_indexed: int = 0
    chunks_indexed: int = 0
    active_parts: int = 0
    inventory_verified: bool = True


def _ensure_part(
    client: genai.Client,
    store: str,
    directory: Path,
    article: ArticleParts,
    index: int,
    existing: StoredPart | None,
    report: IndexReport,
) -> StoredPart:
    if existing and existing.state == "active":
        return existing
    fields = article.metadata(index)
    if existing:
        document = resume_upload(client, existing)
    else:
        path = directory / f"{article.article_id}-{article.content_hash[:12]}-{index:03d}.md"
        path.write_bytes(article.parts[index - 1].encode("utf-8"))
        operation = start_upload(client, store, path, fields)
        if not operation.error:
            report.files_uploaded += 1
        document = finish_upload(client, store, operation)
    part = stored_part(store, document)
    if part.metadata != fields or (existing and part.name != existing.name):
        raise StoreError("Active document does not match the submitted part.")
    return part


def _stop_writes(exc: Exception, context: str) -> bool:
    # Never echo a provider response or signed upload URL.
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    reason = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
    invalid_key = code == 400 and is_invalid_api_key(exc)
    if invalid_key:
        reason += " API_KEY_INVALID"
    print(f"{context} error={reason}", file=sys.stderr)
    return invalid_key or code in (401, 403, 429)


def _upload_missing(
    client: genai.Client,
    store: str,
    articles: list[ArticleParts],
    plans: dict[int, SyncPlan],
    report: IndexReport,
) -> None:
    with TemporaryDirectory() as directory:
        for number, article in enumerate(articles, 1):
            parts = plans[article.article_id].target.parts
            for index in range(1, len(article.parts) + 1):
                try:
                    parts[index] = _ensure_part(
                        client, store, Path(directory), article, index, parts.get(index), report
                    )
                except Exception as exc:
                    if _stop_writes(exc, f"article={article.article_id} part={index}"):
                        report.inventory_verified = False
                        return
                    break
            if number % 5 == 0 or number == len(articles):
                print(
                    f"processed={number}/{len(articles)} files_uploaded={report.files_uploaded}",
                    file=sys.stderr,
                    flush=True,
                )


def _cleanup(
    client: genai.Client, store: str, plans: dict[int, SyncPlan], report: IndexReport
) -> None:
    for article_id, plan in plans.items():
        for part in plan.removable:
            try:
                delete_document(client, store, part)
            except Exception as exc:
                # A lost response may mean the delete succeeded. Reconcile before retrying.
                if _stop_writes(exc, f"article={article_id} cleanup"):
                    report.inventory_verified = False
                    return
                break


def index_articles(client: genai.Client, store: str, articles: list[ArticleParts]) -> IndexReport:
    """Read the whole store before writing, before cleanup and after any deletions."""
    report = IndexReport(len(articles), sum(len(a.parts) for a in articles))
    plans = plan_sync(articles, read_inventory(client, store))
    before = {key: plan.target.active for key, plan in plans.items()}
    replacing = {key for key, plan in plans.items() if plan.replacing}

    def refresh() -> dict[int, SyncPlan]:
        if report.inventory_verified:
            try:
                return plan_sync(articles, read_inventory(client, store))
            except Exception as exc:
                print(f"Inventory check failed ({type(exc).__name__}).", file=sys.stderr)
                report.inventory_verified = False
        # Preserve individual confirmations for reporting, never for authorizing cleanup.
        return plans

    if any(not plan.target.complete for plan in plans.values()):
        _upload_missing(client, store, articles, plans, report)
        plans = refresh()
    if report.inventory_verified and any(plan.removable for plan in plans.values()):
        _cleanup(client, store, plans, report)
        plans = refresh()

    for article_id, plan in plans.items():
        active = plan.target.active
        report.active_parts += len(active)
        report.files_indexed += len(active - before[article_id])
        if not plan.target.complete or plan.obsolete:
            print(f"article={article_id} incomplete", file=sys.stderr)
            report.failed += 1
        elif active == before[article_id]:
            report.skipped += 1
        elif article_id in replacing:
            report.updated += 1
        else:
            report.added += 1
    report.chunks_indexed = report.files_indexed
    return report
