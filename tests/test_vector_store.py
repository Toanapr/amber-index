"""Check the real Gemini SDK's retry behavior without making network calls."""

import httpx
import pytest
import respx
from google import genai
from google.genai import errors

from src.chunker import ArticleParts
from src.provider_check import SAMPLE
from src.sync import StoredPart, StoreError
from src.vector_store import active_metadata, delete_document, find_store, upload_markdown


def test_transient_errors_retry_reads_but_do_not_repeat_writes():
    base = "https://provider.invalid"
    router = respx.Router(base_url=base)
    listing = router.get("/v1/fileSearchStores").mock(
        side_effect=[
            httpx.Response(429, json={"error": {"code": 429}}),
            httpx.Response(200, json={}),
        ]
    )
    create = router.post("/v1/fileSearchStores").respond(503, json={"error": {"code": 503}})
    upload = router.post("/upload/v1/fileSearchStores/test:uploadToFileSearchStore").respond(
        503, json={"error": {"code": 503}}
    )
    with httpx.Client(transport=httpx.MockTransport(router.handler)) as http:
        options = {
            "httpx_client": http,
            "base_url": base,
            "api_version": "v1",
            "retry_options": {"attempts": 3, "initial_delay": 0.01, "jitter": 0.001},
        }
        with genai.Client(api_key="offline-test", http_options=options) as client:
            with pytest.raises(errors.ServerError):
                find_store(client, "sample", create=True)
            with pytest.raises(errors.ServerError):
                upload_markdown(client, "fileSearchStores/test", SAMPLE, {"article_id": "test"})
    assert listing.call_count == 2
    assert create.call_count == upload.call_count == 1


def test_document_inventory_reads_every_page_with_the_sdk():
    base = "https://provider.invalid"
    store = "fileSearchStores/test"
    article = ArticleParts(
        7, "https://support.optisigns.com/hc/en-us/articles/7-Guide", "e" * 64, ("one", "two")
    )

    def part(position):
        return {
            "name": f"{store}/documents/part-{position}",
            "state": "STATE_ACTIVE",
            "customMetadata": [
                {"key": k, "stringValue": v} for k, v in article.metadata(position).items()
            ],
        }

    router = respx.Router(base_url=base)
    listing = router.get(f"/v1/{store}/documents").mock(
        side_effect=[
            httpx.Response(200, json={"documents": [part(2)], "nextPageToken": "page-two"}),
            httpx.Response(200, json={"documents": [part(1)]}),
        ]
    )
    with httpx.Client(transport=httpx.MockTransport(router.handler)) as http:
        options = {"httpx_client": http, "base_url": base, "api_version": "v1"}
        with genai.Client(api_key="offline-test", http_options=options) as client:
            assert active_metadata(client, store) == [article.metadata(2), article.metadata(1)]
    assert listing.call_count == 2
    assert listing.calls[1].request.url.params["pageToken"] == "page-two"


def test_delete_targets_one_owned_document_with_its_chunks_and_never_replays():
    base = "https://provider.invalid"
    store = "fileSearchStores/test"
    name = f"{store}/documents/old-part"
    article = ArticleParts(
        7, "https://support.optisigns.com/hc/en-us/articles/7-Guide", "e" * 64, ("old",)
    )
    fields = article.metadata(1)
    router = respx.Router(base_url=base)
    deletion = router.delete(f"/v1/{name}").respond(503, json={"error": {"code": 503}})
    with httpx.Client(transport=httpx.MockTransport(router.handler)) as http:
        options = {
            "httpx_client": http,
            "base_url": base,
            "api_version": "v1",
            "retry_options": {"attempts": 3, "initial_delay": 0.01},
        }
        with genai.Client(api_key="offline-test", http_options=options) as client:
            for invalid in (
                StoredPart(name, fields | {"managed_by": "foreign"}, "active"),
                StoredPart(name.replace("test", "other"), fields, "active"),
                StoredPart(name + "/../other", fields, "active"),
            ):
                with pytest.raises(StoreError):
                    delete_document(client, store, invalid)
            assert not router.calls
            with pytest.raises(errors.ServerError):
                delete_document(client, store, StoredPart(name, fields, "active"))
    assert deletion.call_count == 1
    assert deletion.calls[0].request.url.params["force"].lower() == "true"
