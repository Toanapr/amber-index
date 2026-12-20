"""Isolate tests from local settings and simulate Gemini document state."""

from hashlib import sha256
from itertools import count
from unittest.mock import MagicMock

import pytest
from google.genai import types

from src import vector_store
from src.vector_store import FULL_STORE_NAME

STORE = "fileSearchStores/test-index"


@pytest.fixture(autouse=True)
def clean_workspace(tmp_path, monkeypatch):
    # Resolve .env and relative article paths inside this test's directory.
    monkeypatch.chdir(tmp_path)
    for name in (
        "API_KEY",
        "VECTOR_STORE_ID",
        "ARTICLE_DIR",
        "CHAT_PUBLIC_DOMAIN",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-private")
    monkeypatch.setattr(vector_store, "sleep", lambda delay: None)
    client = MagicMock()
    client.__enter__.return_value = client
    monkeypatch.setattr(vector_store.genai, "Client", lambda **kwargs: client)
    stores = client.file_search_stores
    stores.list.return_value = []
    stores.get.return_value = stores.create.return_value = types.FileSearchStore(
        name=STORE, display_name=FULL_STORE_NAME
    )
    names = count(1)
    documents = {}
    stores.documents.list.side_effect = lambda parent, config: iter(list(documents.values()))
    stores.documents.get.side_effect = lambda name: documents[name]

    def upload(*, file_search_store_name, file, config):
        assert file_search_store_name == STORE
        assert config.mime_type == "text/markdown"
        assert config.http_options.retry_options.attempts == 1
        fields = {item.key: item.string_value for item in config.custom_metadata}
        assert sha256(file.read_bytes()).hexdigest() == fields["part_hash"]
        name = f"{STORE}/documents/part-{next(names)}"
        documents[name] = types.Document(
            name=name, state="STATE_ACTIVE", custom_metadata=config.custom_metadata
        )
        return types.UploadToFileSearchStoreOperation(
            done=True, response=types.UploadToFileSearchStoreResponse(document_name=name)
        )

    def delete(*, name, config):
        assert config.force and config.http_options.retry_options.attempts == 1
        del documents[name]

    stores.documents.delete.side_effect = delete
    stores.upload_to_file_search_store.side_effect = upload
    return client, stores, documents
