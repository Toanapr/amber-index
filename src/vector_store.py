"""Gemini File Search operations shared by the provider check and importer."""

import re
from collections import defaultdict
from pathlib import Path
from time import monotonic, sleep

from google import genai
from google.genai import types

SAMPLE_STORE_NAME = "amber-index-phase-01"
FULL_STORE_NAME = "amber-index-articles"
EMBEDDING_MODEL = "models/gemini-embedding-2"

# Reconcile an uncertain write by listing remote state on the next run.
WRITE_OPTIONS = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1))


class StoreError(RuntimeError):
    """A store or document could not be verified."""


def gemini_client(api_key: str) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options={
            "timeout": 45_000,
            "retry_options": {"attempts": 3, "initial_delay": 1, "max_delay": 5},
        },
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


def list_documents(client: genai.Client, store: str) -> list[types.Document]:
    # Iterating the SDK pager fetches every page. Finish validation before any writes.
    documents = list(client.file_search_stores.documents.list(parent=store))
    for document in documents:
        if not document.name or not document.name.startswith(f"{store}/documents/"):
            raise StoreError("Unexpected document outside the selected store.")
        document_metadata(document)
    return documents


def active_metadata(client: genai.Client, store: str) -> list[dict[str, str]]:
    """Require one complete, active version per source before accepting its citations."""
    active = []
    versions = {}
    failed_articles = set()
    positions = defaultdict(set)
    for doc in list_documents(client, store):
        fields = document_metadata(doc)
        article = fields["article_id"]
        if doc.state == types.DocumentState.STATE_FAILED:
            failed_articles.add(article)
            continue
        if doc.state != types.DocumentState.STATE_ACTIVE:
            raise StoreError("Indexing is still in progress. Retry once the import finishes.")
        version = (fields["content_hash"], fields["source_url"], int(fields["chunk_count"]))
        if versions.setdefault(article, version) != version:
            raise StoreError(f"Multiple versions of article {article} are in the store.")
        if fields["chunk_index"] in positions[article]:
            raise StoreError(f"Duplicate active part for article {article}.")
        positions[article].add(fields["chunk_index"])
        active.append(fields)
    incomplete = any(len(positions[k]) != count for k, (_, _, count) in versions.items())
    if not active or failed_articles.difference(versions) or incomplete:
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
    if not operation.response.document_name.startswith(f"{store}/documents/"):
        raise StoreError("The uploaded document belongs to a different store.")
    document = client.file_search_stores.documents.get(name=operation.response.document_name)
    return wait_for_document(client, document, deadline)


def upload_markdown(
    client: genai.Client, store: str, path: Path, metadata: dict[str, str], *, timeout: float = 90
) -> None:
    operation = start_upload(client, store, path, metadata)
    finish_upload(client, store, operation, timeout=timeout)
