"""Exercise the daily command with fresh directories, mocked Zendesk and one shared store."""

import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from google.genai import errors, types

from main import main
from src import chunker
from src.config import MIN_ARTICLES, SECTION_IDS, YOUTUBE_ARTICLE_ID, load_settings
from src.scraper import ORIGIN
from src.vector_store import active_metadata, document_metadata

MULTIPART = "<p>" + "First step. " * 110 + "</p><p>" + "Next step. " * 40 + "</p>"
FIXTURES = Path(__file__).parent / "fixtures"


def record(article_id):
    return {
        "id": article_id,
        "section_id": SECTION_IDS[article_id % len(SECTION_IDS)],
        "title": f"Guide {article_id}",
        "body": "<p>Open Apps.</p>",
        "html_url": f"{ORIGIN}/hc/en-us/articles/{article_id}-Help",
        "updated_at": "2026-12-18T12:00:00Z",
        "draft": False,
        "locale": "en-us",
    }


@pytest.fixture
def source(monkeypatch, respx_mock):
    # Small, deterministic fixtures need no tokenizer cache or live requests.
    monkeypatch.setattr(chunker, "token_count", len)
    rows = {i: record(i) for i in [*range(1, MIN_ARTICLES), YOUTUBE_ARTICLE_ID]}

    def page(request):
        section = int(request.url.path.split("/")[-2])
        articles = [row for row in rows.values() if row["section_id"] == section]
        return httpx.Response(200, json={"articles": articles, "meta": {"has_more": False}})

    for section in SECTION_IDS:
        url = f"{ORIGIN}/api/v2/help_center/en-us/sections/{section}/articles.json"
        respx_mock.get(url).mock(side_effect=page)
    return rows


@pytest.fixture
def paginated_guide(source, respx_mock):
    """Put an old copy on page one and the current guide on page two."""
    guide = source[YOUTUBE_ARTICLE_ID]
    guide["body"] = "\n".join(
        (FIXTURES / name).read_text(encoding="utf-8") for name in ("guide.html", "code.html")
    )
    section = guide["section_id"]
    endpoint = f"{ORIGIN}/api/v2/help_center/en-us/sections/{section}/articles"
    following = f"{endpoint}?page[after]=guide%2B2&page[size]=100"
    first = [
        row
        for row in source.values()
        if row["section_id"] == section and row["id"] != YOUTUBE_ARTICLE_ID
    ]
    first.append(guide | {"updated_at": "2026-12-17T10:00:00Z", "body": "<p>Old guide.</p>"})
    draft = record(501) | {"section_id": section, "draft": True}
    empty = record(502) | {"section_id": section, "body": "<p>&nbsp;</p>"}
    respx_mock.get(endpoint + ".json").respond(
        json={"articles": first, "meta": {"has_more": True}, "links": {"next": following}}
    )
    return respx_mock.get(following).respond(
        json={"articles": [draft, guide, empty], "meta": {"has_more": False}}
    )


@pytest.fixture
def run(fake, source, monkeypatch, capsys, tmp_path):
    _, stores, _ = fake
    stores.list.return_value = [stores.get.return_value]
    runs = set()

    def invoke(expected_exit=0):
        folder = tmp_path / f"run-{len(runs)}"
        assert not folder.exists()
        monkeypatch.setenv("ARTICLE_DIR", str(folder))
        stores.reset_mock()
        assert main([]) == expected_exit
        output = capsys.readouterr()
        assert "test-private" not in output.err + output.out
        assert "fileSearchStores/" not in output.out
        assert len(output.out.splitlines()) == 1
        report = json.loads(output.out)
        assert UUID(report["run_id"]).version == 4 and report["run_id"] not in runs
        runs.add(report["run_id"])
        assert datetime.fromisoformat(report["time_utc"]).tzinfo == UTC
        assert report["duration_s"] >= 0
        assert report["fetched"] == sum(
            report[k] for k in ("added", "updated", "skipped", "failed")
        )
        assert report["chunks_indexed"] == report["files_indexed"]
        if expected_exit == 0:
            assert report["inventory_verified"] and report["failed"] == 0
            assert report["active_parts"] == report["planned_parts"]
            assert report["fetched"] == len(source) == len(list(folder.glob("*.md")))
            assert len(json.loads((folder / "zendesk.json").read_bytes())) == len(source)
        elif report["failed"] == 1:
            assert "article=1 " in output.err
        return report

    return invoke


def uploads(stores):
    result = []
    for call in stores.upload_to_file_search_store.call_args_list:
        fields = {m.key: m.string_value for m in call.kwargs["config"].custom_metadata}
        result.append((int(fields["article_id"]), int(fields["chunk_index"])))
    return result


def versions(docs, article_id):
    return {
        name: document_metadata(doc)
        for name, doc in docs.items()
        if document_metadata(doc)["article_id"] == str(article_id)
    }


def test_paginated_import_keeps_the_latest_guide_from_html_to_upload(
    run, paginated_guide, source, fake
):
    _, stores, docs = fake
    guide = source[YOUTUBE_ARTICLE_ID]
    first = run()
    assert first["added"] == MIN_ARTICLES
    assert first["files_uploaded"] == first["files_indexed"] == MIN_ARTICLES + 1
    assert uploads(stores) == [(i, 1) for i in sorted(source)] + [(YOUTUBE_ARTICLE_ID, 2)]
    directory = load_settings().article_dir
    (path,) = directory.glob(f"{YOUTUBE_ARTICLE_ID}-*.md")
    markdown = path.read_text(encoding="utf-8")
    assert "Old guide." not in markdown and "trackClicks" not in markdown
    assert "> **TIP**" in markdown and "[playback help](../playback)" in markdown
    assert 'if visible:\n    print("a  b")\n\n    print("```")' in markdown

    fields = list(versions(docs, YOUTUBE_ARTICLE_ID).values())
    assert {m["source_url"] for m in fields} == {guide["html_url"]}
    assert {m["content_hash"] for m in fields} == {sha256(path.read_bytes()).hexdigest()}
    header = f"# {guide['title']}\n\nArticle URL: {guide['html_url']}\n\n"
    before, after = markdown.split("\n\n## Room source\n")
    expected = [before + "\n", header + "## Room source\n" + after]
    assert [m["part_hash"] for m in fields] == [
        sha256(text.encode()).hexdigest() for text in expected
    ]

    assert run()["skipped"] == MIN_ARTICLES
    assert paginated_guide.call_count == 2 and not uploads(stores)
    stores.documents.delete.assert_not_called()


def test_lost_second_page_aborts_before_opening_the_store(run, paginated_guide, fake):
    _, stores, docs = fake
    run()
    original = set(docs)
    paginated_guide.respond(404)
    report = run(1)
    assert report["error_stage"] == "collection" and not report["inventory_verified"]
    assert report["files_uploaded"] == 0 and set(docs) == original
    stores.list.assert_not_called()
    stores.documents.list.assert_not_called()
    stores.documents.delete.assert_not_called()
    assert not uploads(stores)


def test_four_fresh_imports_only_publish_new_and_changed_ids(run, source, fake, respx_mock):
    _, stores, docs = fake
    first = run()
    assert first["added"] == first["files_uploaded"] == first["files_indexed"] == MIN_ARTICLES
    assert uploads(stores) == [(i, 1) for i in sorted(source)]
    original = set(docs)
    previous = set(versions(docs, 1))

    source[2].update(updated_at="2026-12-20T12:00:00Z", body='<p style="color:red">Open Apps.</p>')
    repeat = run()
    assert repeat["skipped"] == MIN_ARTICLES
    assert repeat["files_uploaded"] == repeat["chunks_indexed"] == 0
    assert not uploads(stores) and set(docs) == original
    stores.documents.delete.assert_not_called()
    stores.documents.list.assert_called_once()

    source[1]["body"] = "<p>Choose a video.</p>"
    source[100] = record(100)
    changed = run()
    assert changed["added"] == changed["updated"] == 1 and changed["skipped"] == MIN_ARTICLES - 1
    assert changed["files_uploaded"] == changed["chunks_indexed"] == 2
    assert uploads(stores) == [(1, 1), (100, 1)]
    assert original - set(docs) == previous and len(docs) == MIN_ARTICLES + 1

    final = run()
    assert final["skipped"] == MIN_ARTICLES + 1
    assert final["files_uploaded"] == final["chunks_indexed"] == 0 and not uploads(stores)
    stores.documents.delete.assert_not_called()
    assert len(respx_mock.calls) == 4 * len(SECTION_IDS)


@pytest.mark.parametrize(
    ("field", "replacement"),
    [("title", "New title"), ("html_url", f"{ORIGIN}/hc/en-us/articles/1-Renamed")],
)
def test_title_and_public_url_are_part_of_the_version(run, source, fake, field, replacement):
    _, stores, docs = fake
    run()
    previous = versions(docs, 1)
    assert run()["skipped"] == MIN_ARTICLES and not uploads(stores)
    source[1][field] = replacement
    changed = run()
    assert changed["updated"] == 1 and changed["skipped"] == MIN_ARTICLES - 1
    assert uploads(stores) == [(1, 1)] and set(previous).isdisjoint(docs)
    assert next(iter(versions(docs, 1).values()))["source_url"] == source[1]["html_url"]


@pytest.mark.parametrize("failure", ["timeout", "failed", "lost_response"])
def test_interrupt_replacement_keep_old_citations_and_resume_missing_parts(
    run, source, fake, failure
):
    client, stores, docs = fake
    run()
    previous = versions(docs, 1)
    source[1]["body"] = MULTIPART
    source[2]["body"] = "<p>Update another article too.</p>"
    upload = stores.upload_to_file_search_store
    original = upload.side_effect

    def interrupt(**kwargs):
        if upload.call_count != 2:
            return original(**kwargs)
        if failure == "timeout":
            raise TimeoutError("test-private")
        operation = original(**kwargs)
        if failure == "lost_response":
            raise TimeoutError("test-private")
        docs[operation.response.document_name].state = types.DocumentState.STATE_FAILED
        return operation

    upload.side_effect = interrupt
    partial = run(1)
    assert partial["failed"] == partial["updated"] == 1 and partial["skipped"] == MIN_ARTICLES - 2
    assert uploads(stores) == [(1, 1), (1, 2), (2, 1)]
    assert set(previous) <= set(docs)
    visible = active_metadata(client, stores.get.return_value.name)
    assert [m for m in visible if m["article_id"] == "1"] == list(previous.values())

    upload.side_effect = original
    retry = run()
    assert retry["updated"] == 1 and retry["skipped"] == MIN_ARTICLES - 1
    expected = [(1, 3)] if failure == "lost_response" else [(1, 2), (1, 3)]
    assert uploads(stores) == expected and retry["chunks_indexed"] == len(expected)
    final = versions(docs, 1)
    assert set(previous).isdisjoint(docs)
    assert sorted(m["chunk_index"] for m in final.values()) == ["1", "2", "3"]
    assert len({m["content_hash"] for m in final.values()}) == 1
    assert len(docs) == retry["active_parts"]
    assert run()["skipped"] == MIN_ARTICLES and not uploads(stores)


@pytest.mark.parametrize("failure", ["partial_listing", "missing_part", "cleanup", "silent_delete"])
def test_cleanup_requires_a_verified_replacement_and_retries_without_uploads(
    run, source, fake, failure
):
    _, stores, docs = fake
    run()
    old = set(versions(docs, 1))
    source[1]["body"] = MULTIPART
    listing = stores.documents.list
    delete = stores.documents.delete
    original_listing, original_delete = listing.side_effect, delete.side_effect

    def incomplete(*, parent, config):
        for doc in original_listing(parent=parent, config=config):
            if listing.call_count == 2 and document_metadata(doc)["chunk_index"] == "3":
                if failure == "partial_listing":
                    raise TimeoutError("test-private")
                continue
            yield doc

    if failure in ("partial_listing", "missing_part"):
        listing.side_effect = incomplete
    elif failure == "cleanup":
        delete.side_effect = TimeoutError("test-private")
    else:
        delete.side_effect = lambda **kwargs: None
    report = run(1)
    assert report["failed"] == 1 and report["updated"] == 0 and old <= set(docs)
    assert report["inventory_verified"] is (failure != "partial_listing")
    if failure in ("partial_listing", "missing_part"):
        delete.assert_not_called()
    else:
        delete.assert_called_once()
    listing.side_effect, delete.side_effect = original_listing, original_delete
    retry = run()
    assert retry["skipped"] == MIN_ARTICLES and retry["files_uploaded"] == 0
    assert not uploads(stores) and old.isdisjoint(docs)
    delete.assert_called_once()


def test_missing_article_and_incomplete_scan_never_remove_documents(run, source, fake):
    _, stores, docs = fake
    source[100] = record(100)
    run()
    original = set(docs)
    del source[100]
    assert run()["skipped"] == MIN_ARTICLES
    assert set(docs) == original
    stores.documents.delete.assert_not_called()
    del source[1]
    aborted = run(1)
    assert aborted["error_stage"] == "collection" and not aborted["inventory_verified"]
    assert aborted["fetched"] == 0 and set(docs) == original
    stores.list.assert_not_called()
    stores.documents.list.assert_not_called()
    assert not uploads(stores)
    stores.documents.delete.assert_not_called()


def test_reverted_edit_keeps_previous_files_and_retires_only_the_partial_copy(run, source, fake):
    _, stores, docs = fake
    run()
    original = set(docs)
    body = source[1]["body"]
    source[1]["body"] = MULTIPART
    upload = stores.upload_to_file_search_store
    normal = upload.side_effect

    def interrupt(**kwargs):
        if upload.call_count == 2:
            raise TimeoutError("test-private")
        return normal(**kwargs)

    upload.side_effect = interrupt
    assert run(1)["failed"] == 1 and len(docs) == len(original) + 1
    source[1]["body"] = body
    upload.side_effect = normal
    assert run()["skipped"] == MIN_ARTICLES
    assert not uploads(stores) and set(docs) == original
    stores.documents.delete.assert_called_once()


def test_lost_delete_response_is_resolved_by_listing_without_replaying(run, source, fake):
    _, stores, docs = fake
    run()
    old = set(versions(docs, 1))
    source[1]["body"] = "<p>Changed step.</p>"
    delete = stores.documents.delete
    normal = delete.side_effect

    def lose_response(**kwargs):
        normal(**kwargs)
        raise TimeoutError("test-private")

    delete.side_effect = lose_response
    assert run()["updated"] == 1 and old.isdisjoint(docs)
    delete.assert_called_once()
    assert run()["skipped"] == MIN_ARTICLES and not uploads(stores)
    delete.assert_not_called()


def test_revoked_key_stops_cleanup_and_retry_reuses_both_replacements(run, source, fake):
    _, stores, docs = fake
    run()
    old = set(versions(docs, 1)) | set(versions(docs, 2))
    for article_id in (1, 2):
        source[article_id]["body"] = "<p>New playback settings.</p>"
    delete = stores.documents.delete
    normal = delete.side_effect
    delete.side_effect = errors.ClientError(
        400, {"error": {"message": "test-private", "details": [{"reason": "API_KEY_INVALID"}]}}
    )
    interrupted = run(1)
    assert not interrupted["inventory_verified"] and interrupted["failed"] == 2
    assert uploads(stores) == [(1, 1), (2, 1)]
    delete.assert_called_once()
    assert old <= set(docs)

    delete.side_effect = normal
    retry = run()
    assert retry["skipped"] == MIN_ARTICLES and not uploads(stores)
    assert delete.call_count == 2 and {c.kwargs["name"] for c in delete.call_args_list} == old
    assert set(docs).isdisjoint(old) and len(docs) == MIN_ARTICLES


@pytest.mark.parametrize("stage", ["conversion", "store", "sync"])
def test_fatal_errors_emit_one_safe_summary_and_never_write(run, source, fake, stage):
    _, stores, _ = fake
    if stage == "conversion":
        source[1]["body"] = "<nav>Navigation only</nav>"
    elif stage == "store":
        stores.list.side_effect = errors.ClientError(403, {"error": {"message": "test-private"}})
    else:
        stores.documents.list.side_effect = TimeoutError("test-private")
    report = run(1)
    assert report["error_stage"] == stage and not report["inventory_verified"]
    assert report["failed"] == MIN_ARTICLES and report["files_uploaded"] == 0
    stores.upload_to_file_search_store.assert_not_called()
    stores.documents.delete.assert_not_called()
