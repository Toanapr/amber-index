import json
from hashlib import sha256
from unittest.mock import MagicMock

import pytest
from google.genai import errors, interactions, types

from main import main
from src import provider_check as check
from src import vector_store

STORE = "fileSearchStores/sample"
DOCUMENT = f"{STORE}/documents/youtube"
ANSWER = (
    "* In Files/Assets select Apps, then YouTube.\n"
    "* Paste the video URL and select Save.\n\n"
    f"Article URL: {check.ARTICLE_URL}"
)
PASSAGE = "Retrieved text from the article."


def gemini_reply(*, answer=ANSWER, store=STORE, url=check.ARTICLE_URL):
    citation = interactions.FileCitation(
        source=PASSAGE, document_uri=store, custom_metadata={"source_url": url}
    )
    block = interactions.TextContent(text=answer, annotations=[citation, citation])
    return interactions.Interaction(
        status="completed", steps=[interactions.ModelOutputStep(content=[block])]
    )


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("API_KEY", "unit-test-secret")
    monkeypatch.setenv("VECTOR_STORE_ID", "fileSearchStores/production")
    monkeypatch.setattr(vector_store, "sleep", lambda seconds: None)
    sdk = MagicMock()
    monkeypatch.setattr(check.genai, "Client", sdk)
    fake = sdk.return_value.__enter__.return_value
    stores = fake.file_search_stores
    stores.list.return_value = []
    stores.create.return_value = types.FileSearchStore(name=STORE, display_name=check.STORE_NAME)
    stores.documents.list.return_value = []
    stores.upload_to_file_search_store.return_value = types.UploadToFileSearchStoreOperation(
        name="operations/upload", done=False
    )
    fake.operations.get.return_value = types.UploadToFileSearchStoreOperation(
        done=True, response=types.UploadToFileSearchStoreResponse(document_name=DOCUMENT)
    )
    stores.documents.get.return_value = types.Document(name=DOCUMENT, state="STATE_ACTIVE")
    fake.interactions.create.return_value = gemini_reply()
    return fake


def list_uploaded_document(stores, *, state="STATE_ACTIVE"):
    metadata = stores.upload_to_file_search_store.call_args.kwargs["config"].custom_metadata
    stores.list.return_value = [stores.create.return_value]
    stores.documents.list.return_value = [
        types.Document(name=DOCUMENT, state=state, custom_metadata=metadata)
    ]


def test_live_check_indexes_once_then_reuses_store(client, capsys):
    stores = client.file_search_stores
    assert main(["--check-provider"]) == 0
    first = capsys.readouterr().out
    assert "files_uploaded=1 files_indexed=1 chunks_indexed=1 skipped=0" in first
    assert ANSWER in first
    client.operations.get.assert_called_once()
    stores.documents.get.assert_called_once_with(name=DOCUMENT)
    upload = stores.upload_to_file_search_store.call_args.kwargs
    assert upload["file_search_store_name"] == STORE
    assert upload["file"] == check.SAMPLE
    assert upload["config"].mime_type == "text/markdown"
    assert check.genai.Client.call_args.kwargs["http_options"]["retry_options"]["attempts"] == 3
    assert stores.create.call_args.kwargs["config"].http_options.retry_options.attempts == 1
    assert upload["config"].http_options.retry_options.attempts == 1
    metadata = upload["config"].custom_metadata
    attrs = {item.key: item.string_value for item in metadata}
    assert attrs["content_hash"] == sha256(check.SAMPLE.read_bytes()).hexdigest()
    assert attrs["source_url"] == check.ARTICLE_URL
    assert attrs["article_id"] == "360051014713"
    assert attrs["chunk_index"] == attrs["chunk_count"] == "1"
    assert attrs["managed_by"] == "amber-index"

    prompt = (check.ROOT / "REQUIREMENTS.md").read_text().split("```text\n")[1].split("\n```")[0]
    request = client.interactions.create.call_args.kwargs
    assert request["system_instruction"] == prompt
    assert request["input"] == "How do I add a YouTube video?"
    assert request["tools"] == [{"type": "file_search", "file_search_store_names": [STORE]}]
    assert request["store"] is False

    list_uploaded_document(stores)
    assert main(["--check-provider"]) == 0
    assert "files_uploaded=0 files_indexed=0 chunks_indexed=0 skipped=1" in capsys.readouterr().out
    stores.create.assert_called_once()
    stores.upload_to_file_search_store.assert_called_once()


def test_studio_query_returns_only_unique_file_search_passages(client, capsys):
    assert main(["--check-provider"]) == 0
    capsys.readouterr()
    stores = client.file_search_stores
    list_uploaded_document(stores, state="STATE_PENDING")
    assert main(["--studio-query", "How do I add a YouTube video"]) == 0
    assert client.interactions.create.call_args.kwargs["input"] == "How do I add a YouTube video"
    assert json.loads(capsys.readouterr().out) == {"passages": [PASSAGE]}
    stores.create.assert_called_once()
    stores.upload_to_file_search_store.assert_called_once()
    assert stores.documents.get.call_count == 2


def test_studio_query_cannot_create_a_store_or_upload(client):
    stores = client.file_search_stores
    assert main(["--studio-query", check.QUESTION]) == 1
    stores.list.return_value = [stores.create.return_value]
    assert main(["--studio-query", check.QUESTION]) == 1
    stores.create.assert_not_called()
    stores.upload_to_file_search_store.assert_not_called()
    client.interactions.create.assert_not_called()


def test_studio_query_never_passes_an_ungrounded_answer_to_playground(client, capsys):
    stores = client.file_search_stores
    assert main(["--check-provider"]) == 0
    capsys.readouterr()
    list_uploaded_document(stores)
    client.interactions.create.return_value = interactions.Interaction(
        status="completed",
        steps=[interactions.ModelOutputStep(content=[interactions.TextContent(text="No source.")])],
    )
    assert main(["--studio-query", "How do I bake bread?"]) == 0
    assert json.loads(capsys.readouterr().out) == {"passages": []}


def test_ambiguous_store_or_foreign_document_blocks_upload(client):
    stores = client.file_search_stores
    stores.list.return_value = [stores.create.return_value, stores.create.return_value]
    assert main(["--check-provider"]) == 1
    stores.list.return_value = [stores.create.return_value]
    stores.documents.list.return_value = [types.Document(name=DOCUMENT, state="STATE_ACTIVE")]
    assert main(["--check-provider"]) == 1
    stores.create.assert_not_called()
    stores.upload_to_file_search_store.assert_not_called()
    client.interactions.create.assert_not_called()


def test_upload_timeout_is_bounded(client):
    with pytest.raises(vector_store.StoreError, match="Timed out"):
        vector_store.upload_markdown(client, STORE, check.SAMPLE, {}, timeout=0)
    client.operations.get.assert_not_called()


def test_upload_rejects_document_in_different_store(client):
    client.operations.get.return_value = types.UploadToFileSearchStoreOperation(
        done=True,
        response=types.UploadToFileSearchStoreResponse(
            document_name="fileSearchStores/other/documents/youtube"
        ),
    )
    assert main(["--check-provider"]) == 1
    client.file_search_stores.documents.get.assert_not_called()
    client.interactions.create.assert_not_called()


@pytest.mark.parametrize("fault", ["operation", "document"])
def test_indexing_failure_stops_before_query(client, capsys, fault):
    if fault == "operation":
        client.operations.get.return_value = types.UploadToFileSearchStoreOperation(
            done=True, error={"message": "unit-test-secret"}
        )
    else:
        client.file_search_stores.documents.get.return_value = types.Document(state="STATE_FAILED")
    assert main(["--check-provider"]) == 1
    client.interactions.create.assert_not_called()
    output = capsys.readouterr()
    assert "unit-test-secret" not in output.err + output.out
    assert "files_indexed=1" not in output.out


@pytest.mark.parametrize("kwargs", [{"store": "fileSearchStores/other"}, {"url": "wrong"}])
def test_correct_answer_without_matching_retrieval_fails(client, kwargs):
    client.interactions.create.return_value = gemini_reply(**kwargs)
    assert main(["--check-provider"]) == 1


@pytest.mark.parametrize(
    "answer",
    [
        ANSWER.replace("Save", "Exit"),
        ANSWER.replace("Article URL:", "More info:"),
        ANSWER.replace(check.ARTICLE_URL, "https://example.org"),
        ANSWER + "-another-article",
        ANSWER.replace(check.ARTICLE_URL, f"[{check.ARTICLE_URL}](https://example.org)"),
        ANSWER + "\n* step" * 4,
        ANSWER + f"\nArticle URL: {check.ARTICLE_URL}" * 3,
    ],
)
def test_bad_step_or_citation_fails(answer):
    with pytest.raises(vector_store.StoreError):
        check.verify_answer(answer)


def test_markdown_link_to_the_expected_guide_is_accepted():
    check.verify_answer(ANSWER.replace(check.ARTICLE_URL, f"[Guide]({check.ARTICLE_URL})"))


@pytest.mark.parametrize("code, hint", [(403, "API_KEY"), (429, "rate limits")])
def test_failed_request_never_echoes_raw_response(client, capsys, code, hint):
    client.file_search_stores.list.side_effect = errors.ClientError(
        code, {"error": {"message": "rejected unit-test-secret"}}
    )
    assert main(["--check-provider"]) == 1
    output = capsys.readouterr()
    assert str(code) in output.err and hint in output.err
    assert "unit-test-secret" not in output.err + output.out
    client.file_search_stores.create.assert_not_called()


@pytest.mark.parametrize(
    "args", [["--check-provider"], ["--check", "--check-provider"], ["--studio-query", " "]]
)
def test_invalid_cli_never_starts_provider(client, monkeypatch, args):
    monkeypatch.delenv("API_KEY")
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    check.genai.Client.assert_not_called()


@pytest.mark.parametrize("recovers", [True, False])
def test_missing_label_retries_the_same_question_once_without_uploading_again(
    client, capsys, recovers
):
    unlabeled = gemini_reply(answer=ANSWER.replace("Article URL: ", ""))
    client.interactions.create.side_effect = [unlabeled, gemini_reply() if recovers else unlabeled]
    assert main(["--check-provider"]) == (0 if recovers else 1)
    first, second = client.interactions.create.call_args_list
    assert first == second
    client.file_search_stores.upload_to_file_search_store.assert_called_once()
    assert "Retrying the question once" in capsys.readouterr().err
