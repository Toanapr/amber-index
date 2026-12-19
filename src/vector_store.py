"""Gemini File Search operations shared by the provider check and importer."""

import logging
import re
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import monotonic, sleep

from google import genai
from google.genai import types

from src.sync import Inventory, StoredPart, StoreError, group_parts

SAMPLE_STORE_NAME = "amber-index-phase-01"
FULL_STORE_NAME = "amber-index-articles"
EMBEDDING_MODEL = "models/gemini-embedding-2"

# Reconcile an uncertain write by listing remote state on the next run.
WRITE_OPTIONS = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1))


@contextmanager
def gemini_client(api_key: str) -> Iterator[genai.Client]:
    # SDK retries can log raw responses and HTTP clients can log signed upload URLs.
    def warnings_only(record: logging.LogRecord) -> bool:
        return record.levelno >= logging.WARNING

    with ExitStack() as stack:
        for name in ("google_genai._api_client", "httpx", "httpx2"):
            logger = logging.getLogger(name)
            logger.addFilter(warnings_only)
            stack.callback(logger.removeFilter, warnings_only)
        with genai.Client(
            api_key=api_key,
            http_options={
                "timeout": 45_000,
                "retry_options": {"attempts": 3, "initial_delay": 1, "max_delay": 5},
            },
        ) as client:
            yield client


def is_invalid_api_key(exc: Exception) -> bool:
    """Distinguish a rejected Gemini key from a per-document validation error."""
    payload = getattr(exc, "details", None)
    if not isinstance(payload, dict):
        return False
    error = payload.get("error", payload)
    details = error.get("details") if isinstance(error, dict) else None
    return isinstance(details, list) and any(
        isinstance(item, dict) and item.get("reason") == "API_KEY_INVALID" for item in details
    )


def find_store(client: genai.Client, display_name: str, *, create: bool) -> str:
    stores = [s for s in client.file_search_stores.list() if s.display_name == display_name]
    if len(stores) > 1:
        raise StoreError("Multiple stores have the requested name. Resolve the ambiguity first.")
    if stores:
        store = stores[0]
    elif create:
        store = client.file_search_stores.create(
            config=types.CreateFileSearchStoreConfig(
                display_name=display_name,
                embedding_model=EMBEDDING_MODEL,
                http_options=WRITE_OPTIONS,
            )
        )
    else:
        command = "--check-provider" if display_name == SAMPLE_STORE_NAME else "--index"
        raise StoreError(f"No matching store. Run {command} first.")
    if not store.name:
        raise StoreError("Gemini returned a store without a resource name.")
    return store.name


def collection_store(client: genai.Client, store_id: str | None, *, create: bool) -> str:
    """Never create a fallback store when the caller supplied an explicit resource."""
    if not store_id:
        return find_store(client, FULL_STORE_NAME, create=create)
    if not re.fullmatch(r"fileSearchStores/[a-zA-Z0-9_-]+", store_id):
        raise StoreError("VECTOR_STORE_ID must be a full fileSearchStores/... resource name.")
    store = client.file_search_stores.get(name=store_id)
    if store.name != store_id or store.display_name == SAMPLE_STORE_NAME:
        raise StoreError("VECTOR_STORE_ID must identify the full collection, not the sample.")
    return store_id


def document_metadata(document: types.Document) -> dict[str, str]:
    fields = document.custom_metadata or []
    attributes = {item.key: item.string_value for item in fields}
    if len(fields) != len(attributes) or not managed_metadata(attributes):
        raise StoreError("Unexpected document metadata. Use a dedicated Amber Index store.")
    return attributes


def managed_metadata(attributes: dict) -> bool:
    """Restrict the full collection to source-labelled, application-owned documents."""
    if attributes.get("managed_by") != "amber-index":
        return False
    for key in ("article_id", "chunk_index", "chunk_count"):
        if not re.fullmatch(r"[1-9][0-9]{0,19}", str(attributes.get(key, ""))):
            return False
    for key in ("content_hash", "part_hash"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(attributes.get(key, ""))):
            return False
    url = f"https://support.optisigns.com/hc/en-us/articles/{attributes['article_id']}"
    return int(attributes["chunk_index"]) <= int(attributes["chunk_count"]) and bool(
        re.fullmatch(re.escape(url) + r"(?:-[^\s/?#]+)?", str(attributes.get("source_url", "")))
    )


def _check_name(store: str, name: str | None) -> None:
    if not name or not re.fullmatch(re.escape(store) + r"/documents/[a-zA-Z0-9_-]+", name):
        raise StoreError("Unexpected document outside the selected store.")


def stored_part(store: str, document: types.Document) -> StoredPart:
    _check_name(store, document.name)
    states = {
        types.DocumentState.STATE_ACTIVE: "active",
        types.DocumentState.STATE_PENDING: "pending",
        types.DocumentState.STATE_FAILED: "failed",
    }
    if document.state not in states:
        raise StoreError("Unknown document state. Retry after checking the store.")
    return StoredPart(document.name, document_metadata(document), states[document.state])


def read_inventory(client: genai.Client, store: str) -> Inventory:
    # Iterating the SDK pager fetches every page. Finish validation before any writes.
    documents = client.file_search_stores.documents.list(
        parent=store, config=types.ListDocumentsConfig(page_size=20)
    )
    return group_parts(stored_part(store, document) for document in documents)


def delete_document(client: genai.Client, store: str, part: StoredPart) -> None:
    """Remove one verified document and its chunks, leaving the store itself intact."""
    _check_name(store, part.name)
    if not managed_metadata(part.metadata):
        raise StoreError("Cannot remove an unmanaged document.")
    client.file_search_stores.documents.delete(
        name=part.name,
        config=types.DeleteDocumentConfig(force=True, http_options=WRITE_OPTIONS),
    )


def active_metadata(client: genai.Client, store: str) -> list[dict[str, str]]:
    """Keep citing the complete version during an interrupted replacement."""
    active = []
    for article_id, versions in read_inventory(client, store).items():
        complete = [version for version in versions.values() if version.complete]
        if len(complete) != 1:
            raise StoreError(f"Expected one complete version for article {article_id}. Retry sync.")
        active.extend(part.metadata for part in complete[0].parts.values())
    if not active:
        raise StoreError("The collection is empty or incomplete. Run --index first.")
    return active


def _wait(deadline: float) -> None:
    remaining = deadline - monotonic()
    if remaining > 0:
        sleep(min(2, remaining))
    if monotonic() >= deadline:
        raise StoreError("Timed out waiting for indexing. Check the same store on retry.")


def wait_for_document(
    client: genai.Client, document: types.Document, deadline: float
) -> types.Document:
    while document.state == types.DocumentState.STATE_PENDING and document.name:
        _wait(deadline)
        document = client.file_search_stores.documents.get(name=document.name)
    if document.state != types.DocumentState.STATE_ACTIVE:
        raise StoreError("The document did not reach STATE_ACTIVE.")
    return document


def resume_upload(client: genai.Client, part: StoredPart) -> types.Document:
    document = client.file_search_stores.documents.get(name=part.name)
    return wait_for_document(client, document, monotonic() + 90)


def start_upload(
    client: genai.Client, store: str, path: Path, metadata: dict[str, str]
) -> types.UploadToFileSearchStoreOperation:
    return client.file_search_stores.upload_to_file_search_store(
        file_search_store_name=store,
        file=path,
        config=types.UploadToFileSearchStoreConfig(
            display_name=path.name,
            mime_type="text/markdown",
            http_options=WRITE_OPTIONS,
            custom_metadata=[
                types.CustomMetadata(key=key, string_value=value) for key, value in metadata.items()
            ],
        ),
    )


def finish_upload(
    client: genai.Client,
    store: str,
    operation: types.UploadToFileSearchStoreOperation,
    *,
    timeout: float = 90,
) -> types.Document:
    deadline = monotonic() + timeout
    while not operation.done and not operation.error:
        _wait(deadline)
        operation = client.operations.get(operation)
    if operation.error or not operation.response or not operation.response.document_name:
        raise StoreError("Gemini could not index the upload.")
    _check_name(store, operation.response.document_name)
    document = client.file_search_stores.documents.get(name=operation.response.document_name)
    return wait_for_document(client, document, deadline)


def upload_markdown(
    client: genai.Client, store: str, path: Path, metadata: dict[str, str], *, timeout: float = 90
) -> None:
    operation = start_upload(client, store, path, metadata)
    finish_upload(client, store, operation, timeout=timeout)
