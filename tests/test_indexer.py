"""Run the importer against an in-memory implementation of Gemini document state."""

import json
from hashlib import sha256
from unittest.mock import MagicMock

import pytest
from google.genai import errors, types

from main import main
from src import chunker, vector_store
from src.chunker import ArticleParts
from src.indexer import index_articles
from src.vector_store import FULL_STORE_NAME, SAMPLE_STORE_NAME, StoreError, collection_store

STORE = "fileSearchStores/test-index"


def article(article_id, count=2):
    parts = tuple(f"Article {article_id}, part {i}\n" for i in range(1, count + 1))
    return ArticleParts(
        article_id=article_id,
        source_url=f"https://support.optisigns.com/hc/en-us/articles/{article_id}-Help",
        content_hash=sha256("".join(parts).encode()).hexdigest(),
        parts=parts,
    )


def document(item, index, *, state="STATE_ACTIVE", **changes):
    fields = item.metadata(index) | changes
    return types.Document(
        name=f"{STORE}/documents/{item.article_id}-{index}",
        state=state,
        custom_metadata=[types.CustomMetadata(key=k, string_value=v) for k, v in fields.items()],
    )


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("API_KEY", "test-private")
    monkeypatch.delenv("VECTOR_STORE_ID", raising=False)
    monkeypatch.setattr(vector_store, "sleep", lambda delay: None)
    client = MagicMock()
    client.__enter__.return_value = client
    monkeypatch.setattr(vector_store.genai, "Client", lambda **kwargs: client)
    stores = client.file_search_stores
    stores.list.return_value = []
    stores.get.return_value = stores.create.return_value = types.FileSearchStore(
        name=STORE, display_name=FULL_STORE_NAME
    )
    documents = {}
    stores.documents.list.side_effect = lambda parent: iter(list(documents.values()))
    stores.documents.get.side_effect = lambda name: documents[name]

    def upload(*, file_search_store_name, file, config):
        assert file_search_store_name == STORE
        assert config.mime_type == "text/markdown"
        assert config.http_options.retry_options.attempts == 1
        fields = {item.key: item.string_value for item in config.custom_metadata}
        assert sha256(file.read_bytes()).hexdigest() == fields["part_hash"]
        name = f"{STORE}/documents/{fields['article_id']}-{fields['chunk_index']}"
        documents[name] = types.Document(
            name=name, state="STATE_ACTIVE", custom_metadata=config.custom_metadata
        )
        return types.UploadToFileSearchStoreOperation(
            done=True, response=types.UploadToFileSearchStoreResponse(document_name=name)
        )

    stores.upload_to_file_search_store.side_effect = upload
    return client, stores, documents


def test_find_or_create_dedicated_store_and_honor_configured_id(fake):
    client, stores, _ = fake
    assert collection_store(client, None, create=True) == STORE
    config = stores.create.call_args.kwargs["config"]
    assert config.display_name == FULL_STORE_NAME
    assert config.embedding_model == "models/gemini-embedding-2"
    assert config.http_options.retry_options.attempts == 1
    stores.list.return_value = [stores.create.return_value]
    assert collection_store(client, None, create=True) == STORE
    assert collection_store(client, STORE, create=True) == STORE
    stores.get.assert_called_once_with(name=STORE)
    stores.create.assert_called_once()


def test_invalid_or_ambiguous_store_never_falls_back_to_creation(fake):
    client, stores, _ = fake
    with pytest.raises(StoreError):
        collection_store(client, None, create=False)
    stores.list.return_value = [stores.create.return_value] * 2
    with pytest.raises(StoreError, match="Multiple"):
        collection_store(client, None, create=True)
    for invalid in ("bare-id", STORE + "/documents/test", "../bad"):
        with pytest.raises(StoreError):
            collection_store(client, invalid, create=True)
    stores.get.return_value = types.FileSearchStore(name=STORE, display_name=SAMPLE_STORE_NAME)
    with pytest.raises(StoreError, match="sample"):
        collection_store(client, STORE, create=True)
    stores.get.side_effect = errors.ClientError(404, {"error": {"message": "missing"}})
    with pytest.raises(errors.ClientError):
        collection_store(client, STORE, create=True)
    stores.create.assert_not_called()


def test_first_import_and_repeat_use_only_remote_metadata(fake):
    client, stores, docs = fake
    records = [article(10, 3), article(11, 1)]
    first = index_articles(client, STORE, records)
    assert (first.fetched, first.added, first.skipped, first.failed) == (2, 2, 0, 0)
    assert first.files_uploaded == first.files_indexed == first.chunks_indexed == 4
    assert first.planned_parts == first.active_parts == len(docs) == 4
    second = index_articles(client, STORE, records)
    assert (second.added, second.skipped, second.failed) == (0, 2, 0)
    assert second.files_uploaded == second.files_indexed == second.chunks_indexed == 0
    assert second.active_parts == 4
    assert stores.upload_to_file_search_store.call_count == 4
    stores.documents.delete.assert_not_called()


def test_non_contiguous_positions_and_pending_parts_do_not_trigger_duplicate_uploads(fake):
    client, stores, docs = fake
    item = article(30, 3)
    first = document(item, 1)
    pending = document(item, 3, state="STATE_PENDING")
    docs[first.name], docs[pending.name] = first, pending

    def activate(name):
        if name == pending.name:
            docs[name] = document(item, 3)
        return docs[name]

    stores.documents.get.side_effect = activate
    report = index_articles(client, STORE, [item])
    assert report.added == 1 and report.active_parts == 3
    assert report.files_uploaded == 1 and report.files_indexed == 2
    stores.upload_to_file_search_store.assert_called_once()
    assert stores.upload_to_file_search_store.call_args.kwargs["file"].name.endswith("-002.md")


@pytest.mark.parametrize("error", ["foreign", "duplicate", "wrong hash", "mismatched source"])
def test_inventory_error_blocks_the_entire_batch_before_writes(fake, error):
    client, stores, _ = fake
    item = article(40, 3)
    bad = {
        "foreign": document(item, 2, managed_by="other"),
        "duplicate": document(item, 1),
        "wrong hash": document(item, 2, content_hash="f" * 64),
        "mismatched source": document(item, 2, source_url="https://example.org/"),
    }[error]
    stores.documents.list.side_effect = lambda parent: iter([document(item, 1), bad])
    with pytest.raises(StoreError):
        index_articles(client, STORE, [article(1), item])
    stores.upload_to_file_search_store.assert_not_called()
    stores.documents.delete.assert_not_called()


def test_interrupted_import_retries_only_missing_parts_and_keeps_secrets_private(fake, capsys):
    client, stores, docs = fake
    upload = stores.upload_to_file_search_store
    original = upload.side_effect

    def interrupted(**kwargs):
        if upload.call_count == 2:
            raise TimeoutError("test-private")
        return original(**kwargs)

    upload.side_effect = interrupted
    items = [article(50, 3), article(51, 1)]
    partial = index_articles(client, STORE, items)
    assert (partial.failed, partial.added, partial.active_parts) == (1, 1, 2)
    assert "test-private" not in capsys.readouterr().err
    upload.reset_mock()
    upload.side_effect = original
    complete = index_articles(client, STORE, items)
    assert (complete.failed, complete.added, complete.skipped) == (0, 1, 1)
    assert complete.files_uploaded == 2 and len(docs) == 4
    assert [call.kwargs["file"].name[-6:] for call in upload.call_args_list] == ["002.md", "003.md"]


def test_failed_indexing_does_not_count_as_an_active_file(fake):
    client, stores, docs = fake
    item = article(60, 1)
    original = stores.upload_to_file_search_store.side_effect

    def fail(**kwargs):
        operation = original(**kwargs)
        docs[operation.response.document_name].state = types.DocumentState.STATE_FAILED
        return operation

    stores.upload_to_file_search_store.side_effect = fail
    report = index_articles(client, STORE, [item])
    assert report.failed == 1 and report.files_uploaded == 1
    assert report.active_parts == report.files_indexed == report.chunks_indexed == 0
    stores.upload_to_file_search_store.side_effect = original
    assert index_articles(client, STORE, [item]).added == 1


def test_rate_limit_stops_further_uploads_and_preserves_progress(fake, monkeypatch, capsys):
    _, stores, _ = fake
    records = [article(80, 1), article(81, 1), article(82, 1)]
    monkeypatch.setattr(chunker, "prepare_index", lambda directory: records)
    upload = stores.upload_to_file_search_store
    original = upload.side_effect

    def limited(**kwargs):
        if upload.call_count == 2:
            raise errors.ClientError(429, {"error": {"message": "test-private"}})
        return original(**kwargs)

    upload.side_effect = limited
    assert main(["--index"]) == 1
    output = capsys.readouterr()
    summary = json.loads(output.out)
    assert "test-private" not in output.err + output.out
    assert summary["failed"] == 2 and summary["added"] == 1
    assert summary["files_indexed"] == 1
    assert "HTTP 429" in output.err
    assert upload.call_count == 2


def test_incomplete_first_listing_prevents_writes_even_after_reading_a_page(fake):
    client, stores, _ = fake
    item = article(90, 2)

    def pages(*, parent):
        yield document(item, 1)
        raise TimeoutError("Failed to read page two")

    stores.documents.list.side_effect = pages
    with pytest.raises(TimeoutError):
        index_articles(client, STORE, [item])
    stores.upload_to_file_search_store.assert_not_called()


def test_lost_write_response_is_reconciled_before_retry(fake):
    client, stores, docs = fake
    item = article(91, 2)
    upload = stores.upload_to_file_search_store
    original = upload.side_effect

    def lost_response(**kwargs):
        original(**kwargs)
        raise TimeoutError("A signed URL could appear here")

    upload.side_effect = lost_response
    first = index_articles(client, STORE, [item])
    assert first.failed == 1 and first.active_parts == 1
    assert first.files_uploaded == 0 and first.files_indexed == 1
    upload.side_effect = original
    second = index_articles(client, STORE, [item])
    assert second.added == 1 and second.files_uploaded == 1 and len(docs) == 2
    assert [call.kwargs["file"].name[-6:] for call in upload.call_args_list] == ["001.md", "002.md"]


def test_unverified_final_inventory_exits_nonzero_with_observed_counts(fake, monkeypatch, capsys):
    _, stores, docs = fake
    monkeypatch.setattr(chunker, "prepare_index", lambda directory: [article(92, 2)])
    stores.documents.list.side_effect = [[], TimeoutError("test-private")]
    assert main(["--index"]) == 1
    result = capsys.readouterr()
    assert "test-private" not in result.err + result.out
    summary = json.loads(result.out)
    assert summary["inventory_verified"] is False
    assert summary["active_parts"] == summary["files_indexed"] == len(docs) == 2
    stores.documents.list.side_effect = lambda parent: list(docs.values())
    assert main(["--index"]) == 0
    retry = json.loads(capsys.readouterr().out)
    assert retry["inventory_verified"] is True
    assert retry["files_uploaded"] == 0 and retry["skipped"] == 1
