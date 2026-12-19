"""An in-memory Gemini store shared by indexing and full import tests."""

from hashlib import sha256
from itertools import count
from unittest.mock import MagicMock

import pytest
from google.genai import types

from src import vector_store
from src.vector_store import FULL_STORE_NAME

STORE = "fileSearchStores/test-index"


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("API_KEY", "test-private")
    monkeypatch.delenv("VECTOR_STORE_ID", raising=False)
    monkeypatch.delenv("ARTICLE_DIR", raising=False)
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
    stores.documents.list.side_effect = lambda parent: iter(list(documents.values()))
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
