"""Gemini File Search operations shared by the provider check and importer."""

from pathlib import Path
from time import monotonic, sleep

from google import genai
from google.genai import types

# Reconcile an uncertain write by listing remote state on the next run.
WRITE_OPTIONS = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1))


class StoreError(RuntimeError):
    """A store or document could not be verified."""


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
                embedding_model="models/gemini-embedding-2",
                http_options=WRITE_OPTIONS,
            )
        )
    else:
        raise StoreError("No matching store. Run --check-provider first.")
    if not store.name:
        raise StoreError("Gemini returned a store without a resource name.")
    return store.name


def _wait(deadline: float) -> None:
    remaining = deadline - monotonic()
    if remaining > 0:
        sleep(min(2, remaining))
    if monotonic() >= deadline:
        raise StoreError("Timed out waiting for indexing. Check the same store on retry.")


def wait_for_document(client: genai.Client, document: types.Document, deadline: float) -> None:
    while document.state == types.DocumentState.STATE_PENDING and document.name:
        _wait(deadline)
        document = client.file_search_stores.documents.get(name=document.name)
    if document.state != types.DocumentState.STATE_ACTIVE:
        raise StoreError("The document did not reach STATE_ACTIVE.")


def upload_markdown(
    client: genai.Client, store: str, path: Path, metadata: dict[str, str], *, timeout: float = 90
) -> None:
    operation = client.file_search_stores.upload_to_file_search_store(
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
    deadline = monotonic() + timeout
    while not operation.done and not operation.error:
        _wait(deadline)
        operation = client.operations.get(operation)
    if operation.error or not operation.response or not operation.response.document_name:
        raise StoreError("Gemini could not index the upload.")
    if not operation.response.document_name.startswith(f"{store}/documents/"):
        raise StoreError("The uploaded document belongs to a different store.")
    document = client.file_search_stores.documents.get(name=operation.response.document_name)
    wait_for_document(client, document, deadline)
