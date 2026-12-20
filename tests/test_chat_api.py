"""Exercise local and public chat against Gemini SDK objects without network access."""

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors, interactions, types

from src import chat_api
from src.chat import NO_ANSWER, ChatAnswer, grounded_answer
from src.chunker import ArticleParts
from src.provider_check import ARTICLE_URL, PROMPT, QUESTION, YOUTUBE_ARTICLE_ID

STORE = "fileSearchStores/test-index"
YOUTUBE = ArticleParts(YOUTUBE_ARTICLE_ID, ARTICLE_URL, "a" * 64, ("setup", "save"))
ORIGIN = "http://127.0.0.1:8000"
DOMAIN = "demo.up.railway.app"
PUBLIC = {"Origin": f"https://{DOMAIN}", "X-Real-IP": "192.0.2.1"}
BODY = {"question": QUESTION}


def citation(index=1, *, store=STORE, source="Video setup", **overrides):
    return interactions.FileCitation(
        source=source,
        document_uri=store,
        custom_metadata=YOUTUBE.metadata(index) | overrides,
    )


def reply(text, *annotations):
    block = interactions.TextContent(text=text, annotations=list(annotations))
    return interactions.Interaction(
        status="completed", steps=[interactions.ModelOutputStep(content=[block])]
    )


@pytest.fixture
def api(fake, monkeypatch):
    client, stores, documents = fake
    monkeypatch.setenv("VECTOR_STORE_ID", STORE)
    for index in (1, 2):
        name = f"{STORE}/documents/part-{index}"
        documents[name] = types.Document(
            name=name,
            state="STATE_ACTIVE",
            custom_metadata=[
                types.CustomMetadata(key=k, string_value=v)
                for k, v in YOUTUBE.metadata(index).items()
            ],
        )
    client.interactions.create.return_value = reply(
        f"Use **YouTube**.\n\nArticle URL: {ARTICLE_URL}",
        citation(),
        citation(2, source="Save the asset"),
    )
    with TestClient(chat_api.create_app(), base_url=ORIGIN) as browser:
        yield browser

    stores.create.assert_not_called()
    stores.upload_to_file_search_store.assert_not_called()
    stores.documents.delete.assert_not_called()
    stores.delete.assert_not_called()


def test_chat_uses_read_only_file_search_and_the_original_prompt(api, fake):
    question = "Can I play a video in a playlist?"
    response = api.post(
        "/api/chat", json={"question": f"  {question}  "}, headers={"Origin": ORIGIN}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"answer": "Use **YouTube**.", "sources": [ARTICLE_URL]}
    client, stores, _ = fake
    stores.get.assert_called_once_with(name=STORE)
    stores.list.assert_not_called()
    stores.documents.list.assert_called_once()
    args = client.interactions.create.call_args.kwargs
    assert args["input"] == question
    assert args["system_instruction"] == PROMPT.read_text().strip()
    assert args["tools"] == [{"type": "file_search", "file_search_store_names": [STORE]}]
    assert args["store"] is False


@pytest.mark.parametrize(
    "annotations",
    [
        [],
        [citation(store="fileSearchStores/other")],
        [citation(source="  ")],
        [citation(part_hash="e" * 64)],
        [citation(content_hash="b" * 64)],
        [citation(source_url="https://example.com/")],
    ],
)
def test_no_verified_evidence_means_no_instructions_or_links(api, fake, annotations):
    client, _, _ = fake
    client.interactions.create.return_value = reply(
        f"Unverified advice\nArticle URL: {ARTICLE_URL}", *annotations
    )
    response = api.post("/api/chat", json=BODY)
    assert response.json() == {"answer": NO_ANSWER, "sources": []}


@pytest.mark.parametrize(
    "unverified",
    [
        citation(2, store="fileSearchStores/other"),
        citation(2, content_hash="e" * 64),
        citation(2, part_hash="f" * 64),
        citation(2, source=" "),
        interactions.URLCitation(url="https://example.org/other"),
    ],
)
def test_one_valid_annotation_cannot_vouch_for_a_mixed_answer(api, fake, unverified):
    fake[0].interactions.create.return_value = reply(
        f"Paste the link. An Enterprise plan is required.\nArticle URL: {ARTICLE_URL}",
        unverified,
        citation(),
    )
    assert api.post("/api/chat", json=BODY).json() == {"answer": NO_ANSWER, "sources": []}


def test_no_store_or_incomplete_versions_never_start_a_search(api, fake, monkeypatch):
    client, _, documents = fake
    documents.popitem()
    assert api.post("/api/chat", json=BODY).status_code == 503
    monkeypatch.delenv("VECTOR_STORE_ID")
    assert api.post("/api/chat", json=BODY).status_code == 503
    monkeypatch.delenv("API_KEY")
    assert api.post("/api/chat", json=BODY).status_code == 503
    client.interactions.create.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": "   "},
        {"question": 12},
        {"question": "a" * 1001},
        BODY | {"key": "private"},
    ],
)
def test_question_validation_does_not_echo_request_fields(api, fake, body):
    response = api.post("/api/chat", json=body)
    assert response.status_code == 422
    assert response.json() == {"detail": "Send a question of 1 to 1,000 characters."}
    fake[1].get.assert_not_called()


def test_only_local_same_origin_browsers_can_search(api, fake):
    assert (
        api.post("/api/chat", json=BODY, headers={"Origin": "https://other.test"}).status_code
        == 403
    )
    assert api.post("/api/chat", json=BODY, headers={"Host": "other.test"}).status_code == 400
    assert api.get("/.env").status_code == api.get("/src/config.py").status_code == 404
    fake[1].get.assert_not_called()


@pytest.fixture
def public_chat(api, monkeypatch, tmp_path):
    monkeypatch.setenv("CHAT_PUBLIC_DOMAIN", DOMAIN)
    monkeypatch.setattr(chat_api, "WEB_ROOT", tmp_path)
    (tmp_path / "index.html").write_text("Test chat")
    # Railway forwards the HTTPS browser request to Uvicorn over HTTP.
    with TestClient(chat_api.create_app(), base_url=f"http://{DOMAIN}") as browser:
        yield browser


def test_public_chat_readiness_never_queries_gemini(public_chat, fake, monkeypatch):
    response = public_chat.get("/")
    assert response.text == "Test chat"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    probe = {"Host": "healthcheck.railway.app"}
    assert public_chat.get("/healthz", headers=probe).json() == {"status": "ok"}
    assert public_chat.get("/healthz", headers={"Host": "other.test"}).status_code == 400
    monkeypatch.delenv("VECTOR_STORE_ID")
    assert public_chat.get("/healthz").status_code == 503
    monkeypatch.setenv("VECTOR_STORE_ID", STORE)
    (chat_api.WEB_ROOT / "index.html").unlink()
    assert public_chat.get("/healthz").status_code == 503
    fake[1].get.assert_not_called()


def test_public_chat_rejects_untrusted_or_oversized_requests(public_chat, fake):
    for headers in (
        {},
        {"Origin": "https://other.test"},
        {"Origin": f"http://{DOMAIN}"},
        PUBLIC | {"Host": "healthcheck.railway.app"},
    ):
        assert public_chat.post("/api/chat", headers=headers, json=BODY).status_code == 403
    assert public_chat.post("/api/chat", headers=PUBLIC, content="x" * 16385).status_code == 413
    assert public_chat.post("/api/chat", headers=PUBLIC, content="x").status_code == 415
    stream = public_chat.post("/api/chat", headers=PUBLIC, content=iter([b"{}"]))
    assert stream.status_code == 411
    fake[1].get.assert_not_called()


def test_public_chat_has_individual_and_shared_minute_limits(public_chat, fake, monkeypatch):
    monkeypatch.setattr(chat_api, "monotonic", lambda: 0)
    for number in range(1, 4):
        headers = PUBLIC | {"X-Real-IP": f"192.0.2.{number}"}
        for _ in range(5):
            assert public_chat.post("/api/chat", headers=headers, json=BODY).status_code == 200
        headers["X-Forwarded-For"] = "192.0.2.10"
        assert public_chat.post("/api/chat", headers=headers, json=BODY).status_code == 429
    headers = PUBLIC | {"X-Real-IP": "192.0.2.4"}
    assert public_chat.post("/api/chat", headers=headers, json=BODY).status_code == 429
    assert fake[0].interactions.create.call_count == 15
    monkeypatch.setattr(chat_api, "monotonic", lambda: 60)
    assert public_chat.post("/api/chat", headers=headers, json=BODY).status_code == 200


def test_public_budget_expires_one_question_at_a_time(public_chat, fake, monkeypatch):
    monkeypatch.setattr(chat_api, "DAILY_LIMIT", 2)
    for now in (0, 60):
        monkeypatch.setattr(chat_api, "monotonic", lambda t=now: t)
        assert public_chat.post("/api/chat", headers=PUBLIC, json=BODY).status_code == 200
    other = PUBLIC | {"X-Real-IP": "2001:db8::1"}
    blocked = public_chat.post("/api/chat", headers=other, json=BODY)
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == str(chat_api.DAY - 60)
    assert fake[0].interactions.create.call_count == 2
    monkeypatch.setattr(chat_api, "monotonic", lambda: chat_api.DAY)
    assert public_chat.post("/api/chat", headers=other, json=BODY).status_code == 200
    assert public_chat.post("/api/chat", headers=other, json=BODY).status_code == 429


def test_public_domain_cannot_allow_wildcards(monkeypatch):
    monkeypatch.setenv("CHAT_PUBLIC_DOMAIN", "*.up.railway.app")
    with pytest.raises(ValueError, match="hostname"):
        chat_api.create_app()


def test_request_limit_resets_without_sending_blocked_calls_to_gemini(api, fake, monkeypatch):
    monkeypatch.setattr(chat_api, "monotonic", lambda: 0)
    for _ in range(10):
        assert api.post("/api/chat", json=BODY).status_code == 200
    response = api.post("/api/chat", json=BODY)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    assert fake[0].interactions.create.call_count == 10
    monkeypatch.setattr(chat_api, "monotonic", lambda: 60)
    assert api.post("/api/chat", json=BODY).status_code == 200


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (httpx.ReadTimeout("test-private"), 504),
        (RuntimeError(f"test-private {STORE}"), 502),
        (errors.ClientError(429, {"error": {"message": "test-private"}}), 429),
    ],
)
def test_errors_are_safe_to_display_and_retry(api, fake, error, status, caplog):
    client, _, _ = fake
    client.interactions.create.side_effect = [error, reply("Click Save.", citation())]
    response = api.post("/api/chat", json=BODY)
    assert response.status_code == status
    assert "test-private" not in response.text + caplog.text
    assert STORE not in response.text + caplog.text
    assert api.post("/api/chat", json=BODY).json()["answer"] == "Click Save."


def test_do_not_return_resource_names_or_credentials(api, fake):
    fake[0].interactions.create.return_value = reply(f"test-private {STORE}", citation())
    response = api.post("/api/chat", json=BODY)
    assert response.status_code == 503
    assert response.json() == {"detail": chat_api.UNAVAILABLE}


def test_citations_are_distinct_ordered_by_mention_and_bounded():
    urls = [f"https://support.optisigns.com/hc/en-us/articles/{i}" for i in range(1, 5)]
    passages = dict(zip("abcde", [*urls, urls[0]], strict=True))
    lines = [f"Article URL: {url}" for url in reversed(urls)]
    assert grounded_answer("\n".join(["Guide", *lines]), passages) == ChatAnswer(
        "Guide", [urls[3], urls[2], urls[1]]
    )
    assert grounded_answer("Guide", passages) == ChatAnswer("Guide", urls[:3])
    assert grounded_answer("\n".join(["- Step"] * 6), passages) == ChatAnswer(
        "The full instructions are in the linked OptiSigns guide.", urls[:3]
    )


def test_move_markdown_citations_to_sources_without_losing_steps():
    text = (
        "Sign in at [http://app.optisigns.com/](http://app.optisigns.com/).\n"
        f"* Click **Save**. Article URL: {ARTICLE_URL}\n\n"
        f"For more details, see [the guide]({ARTICLE_URL})."
    )
    assert grounded_answer(text, {"body": ARTICLE_URL}) == ChatAnswer(
        "Sign in at the OptiSigns portal.\n* Click **Save**.", [ARTICLE_URL]
    )


@pytest.mark.parametrize(
    "bad_reference",
    [
        "Article URL: https://support.optisigns.com/hc/en-us/articles/999999999999",
        "Article URL: https://example.org/other",
        "Article URL: missing",
        "Article URL: https://app.optisigns.com/",
        f"Article URL: [{ARTICLE_URL}](https://example.org/other)",
        f"Article URL: [{ARTICLE_URL}](../other)",
        "For more details, see [pricing](https://support.optisigns.com/hc/en-us/articles/123).",
        "[Pricing](https://example.org/other)",
    ],
)
def test_reject_the_whole_answer_when_a_second_reference_is_unverified(bad_reference):
    text = (
        f"Paste the video link.\nArticle URL: {ARTICLE_URL}\n"
        f"You must purchase an Enterprise plan.\n{bad_reference}"
    )
    assert grounded_answer(text, {"Paste a link.": ARTICLE_URL}) == ChatAnswer(NO_ANSWER, [])


def test_incomplete_source_label_cannot_fall_back_to_an_annotation():
    assert grounded_answer("Try this.\n**Article URL:**", {"body": ARTICLE_URL}) == ChatAnswer(
        NO_ANSWER, []
    )


def test_displayed_url_and_markdown_target_must_agree_even_if_both_were_retrieved():
    other = "https://support.optisigns.com/hc/en-us/articles/360060284174"
    text = f"Follow these steps.\nArticle URL: [{ARTICLE_URL}]({other})"
    passages = {"Single video": ARTICLE_URL, "Live schedule": other}
    assert grounded_answer(text, passages) == ChatAnswer(NO_ANSWER, [])


def test_short_and_full_urls_for_the_same_guide_agree():
    short = ARTICLE_URL.split("-How-")[0]
    text = (
        "Sign in at https://app.optisigns.com/ and click Save. "
        f"**Article URL:** [{short}]({ARTICLE_URL})"
    )
    assert grounded_answer(text, {"setup": ARTICLE_URL}) == ChatAnswer(
        "Sign in at the OptiSigns portal and click Save.", [ARTICLE_URL]
    )


def test_resolve_short_zendesk_links_against_this_questions_verified_passages():
    overview = ARTICLE_URL.split("-How-")[0]
    live = "https://support.optisigns.com/hc/en-us/articles/360060284174"
    passages = {"live setup": live + "-Live-Schedule", "comparison": ARTICLE_URL}
    text = (
        "Compare the apps.\n"
        f"For more details, see [overview]({overview}) and [live]({live}).\n"
        f"Article URL: {ARTICLE_URL}"
    )
    assert grounded_answer(text, passages) == ChatAnswer(
        "Compare the apps.", [ARTICLE_URL, live + "-Live-Schedule"]
    )
    assert grounded_answer(f"Play a video.\nArticle URL: {overview}", passages) == ChatAnswer(
        "Play a video.", [ARTICLE_URL]
    )


@pytest.mark.parametrize(
    "suffix", ["3600510147130", "360051014713-Wrong", "360051014713/path", "360051014713?next=x"]
)
def test_near_matches_are_not_short_article_links(suffix):
    url = f"https://support.optisigns.com/hc/en-us/articles/{suffix}"
    assert grounded_answer(f"Try this.\nArticle URL: {url}", {"body": ARTICLE_URL}) == ChatAnswer(
        NO_ANSWER, []
    )


@pytest.mark.parametrize(
    "text",
    [
        "   ",
        f"Article URL: {ARTICLE_URL}",
        "Here's a guide.\nArticle URL: https://example.org/other",
        "I couldn't find that information in the uploaded docs.",
        "I am OptiBot and I can only assist with OptiSigns questions. Ask about Power BI!",
        "I am unable to write that program. Do you need help with the Google Docs app?",
        "Tôi chỉ có thể hỗ trợ các câu hỏi về OptiSigns.",
    ],
)
def test_do_not_attribute_unsupported_or_empty_answers_to_unrelated_hits(text):
    assert grounded_answer(text, {"body": ARTICLE_URL}) == ChatAnswer(NO_ANSWER, [])


def test_refresh_inventory_between_questions_in_the_same_tab(api, fake):
    _, stores, documents = fake
    assert api.post("/api/chat", json=BODY).json()["sources"] == [ARTICLE_URL]
    # A separate importer has since replaced the complete version.
    for document in documents.values():
        for field in document.custom_metadata:
            if field.key == "content_hash":
                field.string_value = "f" * 64
    assert api.post("/api/chat", json=BODY).json() == {"answer": NO_ANSWER, "sources": []}
    assert stores.documents.list.call_count == 2
