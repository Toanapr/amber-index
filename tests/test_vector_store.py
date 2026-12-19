"""Check the real Gemini SDK's retry behavior without making network calls."""

import json
import logging

import httpx
import pytest
from google.genai import errors

from main import main
from src import chunker
from src.chunker import ArticleParts
from src.provider_check import SAMPLE
from src.sync import StoredPart, StoreError
from src.vector_store import (
    active_metadata,
    delete_document,
    find_store,
    gemini_client,
    upload_markdown,
)

BASE = "https://provider.invalid"
STORE = "fileSearchStores/test"
ARTICLE = ArticleParts(
    7, "https://support.optisigns.com/hc/en-us/articles/7-Guide", "e" * 64, ("one", "two")
)


@pytest.fixture(autouse=True)
def sdk_transport(monkeypatch):
    # Route the SDK through the HTTPX backend intercepted by respx.
    monkeypatch.setenv("GOOGLE_GENAI_HTTP_CLIENT", "httpx")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", BASE)
    monkeypatch.setattr("time.sleep", lambda delay: None)


@pytest.mark.parametrize(("status", "attempts"), [(429, 3), (400, 1), (401, 1), (403, 1)])
def test_pinned_store_failure_limits_attempts_and_redacts_errors(
    status, attempts, monkeypatch, respx_mock, capsys, caplog
):
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("API_KEY", "offline-secret")
    monkeypatch.setenv("VECTOR_STORE_ID", STORE)
    monkeypatch.setattr(chunker, "prepare_index", lambda directory: [ARTICLE])
    error = {"code": status, "message": "rejected offline-secret"}
    if status == 400:
        error["details"] = [{"reason": "API_KEY_INVALID"}]
    lookup = respx_mock.get(f"{BASE}/v1/{STORE}").respond(status, json={"error": error})

    assert main(["--index"]) == 1
    output = capsys.readouterr()
    assert "offline-secret" not in output.err + output.out + caplog.text
    assert f"HTTP {status}" in output.err
    assert ("rate limits" if status == 429 else "API_KEY") in output.err
    assert len(respx_mock.calls) == lookup.call_count == attempts
    summary = json.loads(output.out)
    assert summary["error_stage"] == "store" and summary["failed"] == 1
    assert summary["files_uploaded"] == 0 and not summary["inventory_verified"]


def test_resumable_upload_keeps_session_url_out_of_verbose_logs(respx_mock, caplog):
    caplog.set_level(logging.INFO)
    session = f"{BASE}/session?upload_id=private-session"
    start = respx_mock.post(f"{BASE}/upload/v1/{STORE}:uploadToFileSearchStore").respond(
        200, headers={"x-goog-upload-url": session}, json={}
    )
    transfer = respx_mock.post(session).respond(
        403, headers={"x-goog-upload-status": "final"}, json={"error": {"code": 403}}
    )
    with pytest.raises(errors.ClientError), gemini_client("offline-test") as client:
        upload_markdown(client, STORE, SAMPLE, ARTICLE.metadata(1))
    assert start.call_count == transfer.call_count == 1
    assert "private-session" not in caplog.text
    logging.getLogger("httpx").info("Outside the Gemini client")
    assert "Outside the Gemini client" in caplog.text


def test_transient_errors_retry_reads_but_do_not_repeat_writes(respx_mock):
    listing = respx_mock.get(f"{BASE}/v1/fileSearchStores").mock(
        side_effect=[
            httpx.Response(429, json={"error": {"code": 429}}),
            httpx.Response(200, json={}),
        ]
    )
    create = respx_mock.post(f"{BASE}/v1/fileSearchStores").respond(
        503, json={"error": {"code": 503}}
    )
    upload = respx_mock.post(f"{BASE}/upload/v1/{STORE}:uploadToFileSearchStore").respond(
        503, json={"error": {"code": 503}}
    )
    with gemini_client("offline-test") as client:
        with pytest.raises(errors.ServerError):
            find_store(client, "sample", create=True)
        with pytest.raises(errors.ServerError):
            upload_markdown(client, STORE, SAMPLE, {"article_id": "test"})
    assert listing.call_count == 2
    assert create.call_count == upload.call_count == 1


def test_document_inventory_reads_every_page_with_the_sdk(respx_mock):
    def part(position):
        return {
            "name": f"{STORE}/documents/part-{position}",
            "state": "STATE_ACTIVE",
            "customMetadata": [
                {"key": k, "stringValue": v} for k, v in ARTICLE.metadata(position).items()
            ],
        }

    listing = respx_mock.get(f"{BASE}/v1/{STORE}/documents").mock(
        side_effect=[
            httpx.Response(200, json={"documents": [part(2)], "nextPageToken": "page-two"}),
            httpx.Response(200, json={"documents": [part(1)]}),
        ]
    )
    with gemini_client("offline-test") as client:
        assert active_metadata(client, STORE) == [ARTICLE.metadata(2), ARTICLE.metadata(1)]
    assert listing.call_count == 2
    assert listing.calls[0].request.url.params["pageSize"] == "20"
    assert listing.calls[1].request.url.params["pageToken"] == "page-two"


def test_delete_targets_one_owned_document_with_its_chunks_and_never_replays(respx_mock):
    name = f"{STORE}/documents/old-part"
    fields = ARTICLE.metadata(1)
    deletion = respx_mock.delete(f"{BASE}/v1/{name}").respond(503, json={"error": {"code": 503}})
    with gemini_client("offline-test") as client:
        for invalid in (
            StoredPart(name, fields | {"managed_by": "foreign"}, "active"),
            StoredPart(name.replace("test", "other"), fields, "active"),
            StoredPart(name + "/../other", fields, "active"),
        ):
            with pytest.raises(StoreError):
                delete_document(client, STORE, invalid)
        assert not respx_mock.calls
        with pytest.raises(errors.ServerError):
            delete_document(client, STORE, StoredPart(name, fields, "active"))
    assert deletion.call_count == 1
    assert deletion.calls[0].request.url.params["force"].lower() == "true"
