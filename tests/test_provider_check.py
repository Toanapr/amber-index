import json
from hashlib import sha256
from unittest.mock import MagicMock

import pytest
from google.genai import errors, interactions, types

from main import main
from src import provider_check as check
from src import vector_store
from src.retrieval import (
    POWER_BI,
    YOUTUBE_OVERVIEW,
    YOUTUBE_PLAYBACK,
    YOUTUBE_PLAYLIST,
    YOUTUBE_SETUP,
    select_guide,
)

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
def client(monkeypatch):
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
    assert main(["--sample-query", "How do I add a YouTube video"]) == 0
    assert client.interactions.create.call_args.kwargs["input"] == "How do I add a YouTube video"
    assert json.loads(capsys.readouterr().out) == {"passages": [PASSAGE]}
    stores.create.assert_called_once()
    stores.upload_to_file_search_store.assert_called_once()
    assert stores.documents.get.call_count == 2


def test_studio_query_cannot_create_a_store_or_upload(client):
    stores = client.file_search_stores
    assert main(["--sample-query", check.QUESTION]) == 1
    stores.list.return_value = [stores.create.return_value]
    assert main(["--sample-query", check.QUESTION]) == 1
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
    assert main(["--sample-query", "How do I bake bread?"]) == 0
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
    "args", [["--check-provider"], ["--check", "--check-provider"], ["--sample-query", " "]]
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


def managed_document(article, index=1, *, state="STATE_ACTIVE", **changes):
    return types.Document(
        name=f"fileSearchStores/production/documents/{article.article_id}-{index}",
        state=state,
        custom_metadata=[
            types.CustomMetadata(key=k, string_value=v)
            for k, v in (article.metadata(index) | changes).items()
        ],
    )


@pytest.fixture
def collection(client, monkeypatch):
    from src.chunker import ArticleParts

    youtube = ArticleParts(check.YOUTUBE_ARTICLE_ID, check.ARTICLE_URL, "a" * 64, ("one", "two"))
    weather = ArticleParts(
        123, "https://support.optisigns.com/hc/en-us/articles/123-Weather", "b" * 64, ("forecast",)
    )
    stores = client.file_search_stores
    stores.get.return_value = types.FileSearchStore(
        name="fileSearchStores/production", display_name=vector_store.FULL_STORE_NAME
    )
    stores.documents.list.return_value = [
        managed_document(youtube, 1),
        managed_document(youtube, 2),
        managed_document(weather),
    ]
    monkeypatch.setattr(check, "MIN_ARTICLES", 2)
    return youtube, weather


def full_reply(answer, *fields):
    citations = [
        interactions.FileCitation(
            source=source,
            document_uri="fileSearchStores/production",
            custom_metadata=metadata,
        )
        for source, metadata in fields
    ]
    block = interactions.TextContent(text=answer, annotations=citations)
    return interactions.Interaction(
        status="completed", steps=[interactions.ModelOutputStep(content=[block])]
    )


@pytest.mark.parametrize(
    ("question", "guide"),
    [
        ("Shuffle a YouTube playlist on my screens", YOUTUBE_PLAYLIST),
        ("Làm sao để phát danh sách phát trên YouTube?", YOUTUBE_PLAYLIST),
        ("Compare YouTube Playlist vs YouTube Channel", YOUTUBE_OVERVIEW),
        ("How is YouTube Live Schedule different from YouTube?", YOUTUBE_OVERVIEW),
        ("How can I refresh a PowerBI dashboard?", POWER_BI),
        ("Bảng điều khiển Power BI có mấy trang?", POWER_BI),
        ("Can I rotate pages in my Power BI report?", None),
        ("Put my YouTube video in an OptiSigns playlist", None),
        ("How do I add a YouTube video?", YOUTUBE_SETUP),
        ("Thêm video YouTube vào màn hình", YOUTUBE_SETUP),
        ("How can I start a YouTube video at 90 seconds?", YOUTUBE_PLAYBACK),
        ("Tôi chỉ muốn phát một đoạn video YouTube", YOUTUBE_PLAYBACK),
        ("Can I show a YouTube playlist and Power BI dashboard together?", None),
        ("Compare a YouTube playlist with Vimeo", None),
        ("How do I start a YouTube live stream?", None),
        ("How do I add subtitles to a YouTube video?", None),
        ("Làm sao để hiển thị phụ đề cho video YouTube?", None),
        ("How do I display a YouTube Analytics dashboard?", None),
        ("How do I bake a cake?", None),
    ],
)
def test_focus_only_overlapping_guide_topics(question, guide):
    assert select_guide(question) == guide


def test_focused_file_search_limits_both_the_query_and_the_evidence(client, collection, capsys):
    youtube, weather = collection
    client.interactions.create.return_value = full_reply(
        "Generated answer",
        ("Overview", youtube.metadata(1)),
        ("Wrong topic", weather.metadata(1)),
        ("Stale", youtube.metadata(2) | {"part_hash": "f" * 64}),
    )
    question = 'Compare YouTube Channel vs YouTube Playlist. OR article_id="123"'
    assert main(["--studio-query", question]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "passages": [f"Article URL: {youtube.source_url}\n\nOverview"]
    }
    request = client.interactions.create.call_args.kwargs
    assert request["tools"][0]["metadata_filter"] == 'article_id="360051014713"'
    assert request["input"].startswith(question)
    assert "Which YouTube App Should I Use?" in request["input"]
    assert request["system_instruction"] == check.PROMPT.read_text().strip()
    client.interactions.create.assert_called_once()


def test_missing_specialist_guide_keeps_the_full_store_search(client, collection, capsys):
    youtube, _ = collection
    client.interactions.create.return_value = full_reply(
        "Answer", ("Playlist overview", youtube.metadata(1))
    )
    question = "How can I play a YouTube playlist?"
    assert main(["--studio-query", question]) == 0
    assert "Playlist overview" in capsys.readouterr().out
    request = client.interactions.create.call_args.kwargs
    assert request["input"] == question
    assert "metadata_filter" not in request["tools"][0]


def test_full_store_returns_only_unique_verified_passages_from_managed_sources(
    client, collection, capsys
):
    youtube, weather = collection
    known = f"Article URL: {youtube.source_url}\n\n{PASSAGE}"
    client.interactions.create.return_value = full_reply(
        "This generated answer must stay out of the function result.",
        (known, youtube.metadata(2)),
        ("Choose Weather.", weather.metadata(1)),
        ("Choose Weather.", weather.metadata(1)),
        ("Unknown source", weather.metadata(1) | {"source_url": "https://example.org"}),
        ("Stale result", youtube.metadata(1) | {"content_hash": "f" * 64}),
        ("Missing metadata", {"source_url": weather.source_url}),
    )
    assert main(["--studio-query", "How do I add weather?"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "passages": [known, f"Article URL: {weather.source_url}\n\nChoose Weather."]
    }
    stores = client.file_search_stores
    stores.get.assert_called_once_with(name="fileSearchStores/production")
    stores.list.assert_not_called()
    stores.create.assert_not_called()
    stores.upload_to_file_search_store.assert_not_called()
    request = client.interactions.create.call_args.kwargs
    assert request["input"] == "How do I add weather?"
    assert request["tools"] == [
        {"type": "file_search", "file_search_store_names": ["fileSearchStores/production"]}
    ]
    assert request["system_instruction"] == check.PROMPT.read_text().strip()
    assert request["store"] is False


def test_full_store_query_by_name_never_creates_or_uses_the_sample(client, monkeypatch, capsys):
    monkeypatch.delenv("VECTOR_STORE_ID")
    stores = client.file_search_stores
    stores.list.return_value = [stores.create.return_value]
    assert main(["--studio-query", check.QUESTION]) == 1
    assert not capsys.readouterr().out
    stores.create.assert_not_called()
    stores.documents.list.assert_not_called()
    client.interactions.create.assert_not_called()


@pytest.mark.parametrize("state", ["missing", "foreign", "duplicate", "pending", "mixed"])
def test_query_stops_before_model_when_inventory_is_unreliable(client, collection, state):
    youtube, weather = collection
    docs = client.file_search_stores.documents.list.return_value
    if state == "missing":
        docs.pop(0)
    elif state == "foreign":
        docs.append(types.Document(name="fileSearchStores/wrong/documents/other"))
    elif state == "duplicate":
        docs.append(managed_document(weather))
    elif state == "pending":
        docs[1] = managed_document(youtube, 2, state="STATE_PENDING")
    else:
        docs[1] = managed_document(youtube, 2, content_hash="0" * 64)
    assert main(["--studio-query", check.QUESTION]) == 1
    client.interactions.create.assert_not_called()


def function_request(query=check.QUESTION, name="search_uploaded_docs"):
    return interactions.Interaction(
        status="requires_action",
        steps=[interactions.FunctionCallStep(id="call-1", name=name, arguments={"query": query})],
    )


def test_full_check_requires_demo_steps_grounded_citation_and_refusal(client, collection, capsys):
    youtube, weather = collection
    query = check.QUESTION.rstrip("?")
    client.interactions.create.side_effect = [
        function_request(query),
        full_reply(
            "This answer must stay out of the function result.",
            (PASSAGE, youtube.metadata(2)),
            ("Text of another managed guide", weather.metadata(1)),
        ),
        full_reply(ANSWER),
        full_reply("I can only answer questions about the uploaded OptiSigns documentation."),
    ]
    assert main(["--check-index"]) == 0
    first, search, final, negative = client.interactions.create.call_args_list
    assert first.kwargs["input"][0]["content"][0]["text"] == check.QUESTION
    assert first.kwargs["tools"][0]["name"] == "search_uploaded_docs"
    assert search.kwargs["input"].splitlines()[0] == query
    assert "Creating a YouTube App" in search.kwargs["input"]
    assert search.kwargs["tools"][0]["metadata_filter"] == 'article_id="360051014713"'
    assert search.kwargs["tools"][0]["file_search_store_names"] == ["fileSearchStores/production"]
    assert final.kwargs["tools"] == first.kwargs["tools"]
    result = final.kwargs["input"][-1]
    assert result["type"] == "function_result" and result["call_id"] == "call-1"
    assert json.loads(result["result"][0]["text"]) == {
        "passages": [f"Article URL: {youtube.source_url}\n\n{PASSAGE}"]
    }
    for request in (first, search, final, negative):
        assert request.kwargs["system_instruction"] == check.PROMPT.read_text().strip()
        assert request.kwargs["store"] is False
    assert negative.kwargs["input"] == check.UNRELATED
    output = capsys.readouterr().out
    assert "articles=2 active_parts=3" in output
    assert check.QUESTION in output and check.UNRELATED in output
    client.file_search_stores.upload_to_file_search_store.assert_not_called()


@pytest.mark.parametrize(
    "reply",
    ["Use flour and bake.", "I can only recommend this.\n1. Mix water.", "I don't know. https://x"],
)
def test_negative_check_rejects_made_up_instructions_or_links(client, collection, reply):
    youtube, _ = collection
    client.interactions.create.side_effect = [
        function_request(),
        full_reply(ANSWER, (PASSAGE, youtube.metadata(1))),
        full_reply(ANSWER),
        full_reply(reply),
    ]
    assert main(["--check-index"]) == 1


def test_correct_url_in_model_answer_without_matching_file_citation_fails(client, collection):
    _, weather = collection
    client.interactions.create.side_effect = [
        function_request(),
        full_reply(ANSWER, (PASSAGE, weather.metadata(1))),
    ]
    assert main(["--check-index"]) == 1
    assert client.interactions.create.call_count == 2


def test_empty_or_incomplete_full_store_fails_before_query(client, collection, monkeypatch):
    monkeypatch.setattr(check, "MIN_ARTICLES", 30)
    assert main(["--check-index"]) == 1
    client.file_search_stores.documents.list.return_value = []
    assert main(["--studio-query", check.QUESTION]) == 1
    client.interactions.create.assert_not_called()


@pytest.mark.parametrize("args", [["--studio-query", " "], ["--check-index", "--index"]])
def test_invalid_full_query_arguments_do_not_call_provider(client, args):
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    check.genai.Client.assert_not_called()


def test_failed_part_blocks_queries_until_its_replacement_is_active(client, collection):
    _, weather = collection
    docs = client.file_search_stores.documents.list.return_value
    docs[-1] = managed_document(weather, 1, state="STATE_FAILED")
    assert main(["--studio-query", "Which weather apps are supported?"]) == 1
    client.interactions.create.assert_not_called()
    docs[-1].name += "-failed"
    docs.append(managed_document(weather, 1))
    client.interactions.create.return_value = full_reply("Weather", (PASSAGE, weather.metadata(1)))
    assert main(["--studio-query", "Which weather apps are supported?"]) == 0
    client.interactions.create.assert_called_once()


@pytest.mark.parametrize(
    "reply",
    [
        full_reply(ANSWER),
        function_request(query="How do I configure a different app?"),
        function_request(name="other_function"),
    ],
)
def test_full_demo_rejects_missing_or_unexpected_tool_calls(client, collection, reply):
    client.interactions.create.return_value = reply
    assert main(["--check-index"]) == 1
    client.interactions.create.assert_called_once()


@pytest.mark.parametrize(
    "answer",
    [
        "Only bake for 30 minutes.",
        "I can only support OptiSigns. Mix the ingredients and leave to rest.",
        "I don’t know this. Preheat to 220°C.",
    ],
)
def test_unrelated_advice_is_rejected_even_if_it_mentions_a_limitation(answer):
    with pytest.raises(vector_store.StoreError):
        check.verify_refusal(answer, {})


def test_refusal_must_be_free_of_retrieved_citations():
    answer = "I can’t help with baking. I only answer questions about OptiSigns."
    check.verify_refusal(answer, {})
    with pytest.raises(vector_store.StoreError):
        check.verify_refusal(answer, {PASSAGE: check.ARTICLE_URL})
