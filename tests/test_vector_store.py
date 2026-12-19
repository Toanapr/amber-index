"""Check the real Gemini SDK's retry behavior without making network calls."""

import httpx
import pytest
import respx
from google import genai
from google.genai import errors

from src.provider_check import SAMPLE
from src.vector_store import find_store, upload_markdown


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
