"""Exercise Zendesk pagination and the collection CLI without network access."""

import json
from pathlib import Path

import httpx
import pytest

from main import main
from src import scraper
from src.config import MIN_ARTICLES, SECTION_IDS, YOUTUBE_ARTICLE_ID

SECTION = SECTION_IDS[0]
ROOT = "https://support.optisigns.com"
SECTIONS = f"{ROOT}/api/v2/help_center/en-us/sections"
ENDPOINT = f"{SECTIONS}/{SECTION}/articles"
FIRST = ENDPOINT + ".json?page%5Bsize%5D=100"
NEXT = ENDPOINT + "?page%5Bafter%5D=abc%2B123%3D&page%5Bsize%5D=100"
SNAPSHOT = Path("data/articles/zendesk.json")


def record(article_id=YOUTUBE_ARTICLE_ID, **changes):
    return {
        "id": article_id,
        "section_id": SECTION,
        "title": "How to use YouTube",
        "html_url": f"{ROOT}/hc/en-us/articles/{article_id}-Guide",
        "updated_at": "2026-12-18T12:00:00Z",
        "body": '<h2>Setup</h2><p>Open <a href="../apps">Apps</a>.</p><pre>  a\n  b</pre>',
        "draft": False,
        "locale": "en-us",
        **changes,
    }


def page(rows, following=None):
    return {
        "articles": rows,
        "meta": {"has_more": following is not None},
        "links": {"next": following},
    }


@pytest.fixture(autouse=True)
def isolated(monkeypatch, respx_mock):
    delays = []
    monkeypatch.setattr(scraper, "sleep", delays.append)
    monkeypatch.setattr(scraper, "SECTION_IDS", (SECTION,))
    monkeypatch.setattr(scraper, "MIN_ARTICLES", 1)
    return delays


def test_all_sections_and_page_sizes_produce_the_same_snapshot(respx_mock, monkeypatch, capsys):
    monkeypatch.setattr(scraper, "SECTION_IDS", SECTION_IDS)
    monkeypatch.setattr(scraper, "MIN_ARTICLES", MIN_ARTICLES)
    monkeypatch.setenv("ARTICLE_DIR", "out")
    path = Path("out/zendesk.json")
    for index, section in enumerate(SECTION_IDS):
        url = f"{SECTIONS}/{section}/articles"
        rows = [record(section * 10 + n, section_id=section) for n in range(8)]
        if index == 0:
            rows[0] = record()
        if section == 26319006646035:
            rows[-1] = record(360059386254, section_id=section, title="YouTube Playlist")
        respx_mock.get(url + ".json?page[size]=100").respond(json=page(rows))
        current = url + ".json?page[size]=2"
        for start in range(0, len(rows), 2):
            after = start + 2
            following = f"{url}?page[after]={after}&page[size]=2" if after < len(rows) else None
            respx_mock.get(current).respond(json=page(rows[start:after], following))
            current = following

    total = 8 * len(SECTION_IDS)
    assert main(["--collect"]) == 0
    original = path.read_bytes()
    summary = f"fetched={total} pages={len(SECTION_IDS)} filtered=0 duplicates=0"
    assert summary in capsys.readouterr().out
    assert main(["--collect", "--page-size", "2"]) == 0
    assert f"fetched={total} pages={total // 2}" in capsys.readouterr().out
    assert path.read_bytes() == original
    assert len(respx_mock.calls) == 5 * len(SECTION_IDS)
    articles = json.loads(original)
    assert [a["id"] for a in articles] == sorted({a["id"] for a in articles})
    assert {a["section_id"] for a in articles} == set(SECTION_IDS)
    assert any(a["id"] == 360059386254 and a["title"] == "YouTube Playlist" for a in articles)
    assert len(articles) == total
    fields = {"id", "title", "html_url", "body", "updated_at", "section_id"}
    assert articles[0] == {key: value for key, value in record().items() if key in fields}


def test_filter_duplicates_and_keep_the_latest_eligible_version(respx_mock, monkeypatch):
    monkeypatch.setenv("API_KEY", "private-test-key")
    first = [
        record(),
        record(10, draft=True),
        record(11, locale="fr"),
        record(12, body=None),
        record(13, body="  \n"),
        record(14, body="<p>&nbsp;<br></p>"),
        record(15),
    ]
    second = [
        record(15, title="Revised", updated_at="2026-12-19T11:00:00+07:00"),
        record(title="Stale", updated_at="2026-12-18T15:00:00+07:00"),
    ]
    respx_mock.get(FIRST).respond(json=page(first, NEXT))
    respx_mock.get(NEXT).respond(json=page(second))
    result = scraper.collect_articles()
    assert [a.id for a in result.articles] == [15, YOUTUBE_ARTICLE_ID]
    assert [a.title for a in result.articles] == ["Revised", record()["title"]]
    assert (result.pages, result.filtered, result.duplicates) == (2, 5, 2)
    for call in respx_mock.calls:
        assert "private-test-key" not in str(call.request.url) + str(call.request.headers)
        assert "authorization" not in call.request.headers
        assert call.request.extensions["timeout"]["read"] == 15


def test_accept_empty_final_page_and_ignore_stale_link(respx_mock):
    following = ENDPOINT + ".json?page[after]=last&page[size]=100"
    respx_mock.get(FIRST).respond(json=page([record()], following))
    respx_mock.get(following).respond(json={**page([]), "links": {"next": following}})
    result = scraper.collect_articles()
    assert result.pages == 2
    assert len(result.articles) == 1


def test_retain_descriptive_image_and_filter_decorative_content(respx_mock):
    body = '<img src="../example.png" alt="Select Save to finish">'
    rows = [record(body=body), record(42, body='<img alt=" "><script>ignored</script>')]
    respx_mock.get(FIRST).respond(json=page(rows))
    result = scraper.collect_articles()
    assert [a.body for a in result.articles] == [body]
    assert result.filtered == 1


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_retry_then_success_honors_retry_after(status, respx_mock, isolated):
    route = respx_mock.get(FIRST).mock(
        side_effect=[
            httpx.Response(status, headers={"Retry-After": "4"}),
            httpx.ReadTimeout("interrupted"),
            httpx.Response(200, json=page([record()])),
        ]
    )
    assert main(["--collect"]) == 0
    assert route.call_count == 3
    assert isolated == [4, 2]


@pytest.mark.parametrize(
    ("failure", "attempts", "reason"),
    [
        (httpx.Response(401, text="private-error-body"), 1, "HTTP 401"),
        (httpx.Response(403, text="private-error-body"), 1, "HTTP 403"),
        (httpx.Response(404, text="private-error-body"), 1, "HTTP 404"),
        (httpx.Response(429, headers={"Retry-After": "120"}), 1, "Retry-After"),
        (httpx.Response(429, headers={"Retry-After": "bad"}), 1, "Retry-After"),
        (httpx.Response(429), 3, "HTTP 429"),
        (httpx.Response(503), 3, "HTTP 503"),
        (httpx.ConnectTimeout("private-error-body"), 3, "ConnectTimeout"),
        (httpx.Response(200, text="<html>private-error-body</html>"), 1, "invalid JSON"),
    ],
)
def test_failed_page_preserves_previous_snapshot(
    failure, attempts, reason, respx_mock, isolated, capsys
):
    SNAPSHOT.parent.mkdir(parents=True)
    SNAPSHOT.write_text("previous snapshot")
    respx_mock.get(FIRST).respond(json=page([record()], NEXT))
    route = respx_mock.get(NEXT).mock(side_effect=[failure] * attempts)
    assert main(["--collect"]) == 1
    assert route.call_count == attempts
    assert isolated == [1, 2][: attempts - 1]
    output = capsys.readouterr()
    assert f"section={SECTION} page=2" in output.err
    assert reason in output.err
    assert "private-error-body" not in output.err
    assert not output.out
    assert SNAPSHOT.read_text() == "previous snapshot"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"meta": {"has_more": False}}, "article list"),
        ({"articles": [record()]}, "meta.has_more"),
        ({"articles": [record()], "meta": {"has_more": True}}, "links.next"),
        (page([record()], "https://unrelated.invalid/page"), "outside"),
        (page([record()], f"{SECTIONS}/999/articles?page[after]=a"), "outside"),
        (page([record()], FIRST), "cursor"),
        (page([], NEXT), "empty page"),
        (page([]), "no eligible articles"),
        (page([record(draft=True)]), "no eligible articles"),
        (page([record(draft="false")]), "draft status"),
        (page([record(locale=None)]), "locale"),
        (page([{"draft": False, "locale": "en-us"}]), "missing article body"),
        (page([record(body=42)]), "invalid article body"),
        (page([record(html_url=f"{ROOT}/hc/en-us/articles/123-Wrong")]), "public URL"),
        (page([record(section_id=999)]), "ID or section"),
        (page([record(title=" ")]), "metadata"),
        (page([record(updated_at="invalid")]), "updated_at"),
        (page([record(updated_at="2026-12-18T12:00:00")]), "updated_at"),
    ],
)
def test_incomplete_source_stops_the_scan(payload, message, respx_mock):
    respx_mock.get(FIRST).respond(json=payload)
    with pytest.raises(scraper.CollectionError, match=message):
        scraper.collect_articles()
    assert len(respx_mock.calls) == 1


def test_repeated_cursor_stops_before_requesting_it_again(respx_mock):
    respx_mock.get(FIRST).respond(json=page([record()], NEXT))
    respx_mock.get(NEXT).respond(json=page([record()], NEXT + "&other=changed"))
    with pytest.raises(scraper.CollectionError, match="page=2: missing or repeated"):
        scraper.collect_articles()
    assert len(respx_mock.calls) == 2


@pytest.mark.parametrize("youtube", [True, False])
def test_require_thirty_distinct_articles_including_youtube(
    youtube, respx_mock, monkeypatch, capsys
):
    monkeypatch.setattr(scraper, "MIN_ARTICLES", MIN_ARTICLES)
    rows = [record(i) for i in range(1, 31)]
    if youtube:
        rows[-2:] = [record(), record()]
    respx_mock.get(FIRST).respond(json=page(rows))
    assert main(["--collect"]) == 1
    reason = "29 distinct articles" if youtube else f"missing YouTube article {YOUTUBE_ARTICLE_ID}"
    assert reason in capsys.readouterr().err
    assert not SNAPSHOT.exists()


def test_accept_exactly_thirty_distinct_articles(respx_mock, monkeypatch):
    monkeypatch.setattr(scraper, "MIN_ARTICLES", MIN_ARTICLES)
    rows = [record(i) for i in range(1, 30)] + [record()]
    respx_mock.get(FIRST).respond(json=page(rows))
    assert len(scraper.collect_articles().articles) == 30


def test_empty_section_fails_even_when_the_other_sections_have_enough(respx_mock, monkeypatch):
    monkeypatch.setattr(scraper, "SECTION_IDS", SECTION_IDS[:2])
    respx_mock.get(FIRST).respond(json=page([record()]))
    respx_mock.get(f"{SECTIONS}/{SECTION_IDS[1]}/articles.json?page[size]=100").respond(
        json=page([])
    )
    with pytest.raises(scraper.CollectionError, match=f"section={SECTION_IDS[1]}"):
        scraper.collect_articles()


def test_interrupted_write_keeps_previous_bytes_and_cleans_up(respx_mock, monkeypatch):
    SNAPSHOT.parent.mkdir(parents=True)
    SNAPSHOT.write_text("previous snapshot")
    respx_mock.get(FIRST).respond(json=page([record()]))

    def interrupted_write(records, stream, **kwargs):
        stream.write("[")
        raise OSError("disk full")

    monkeypatch.setattr(scraper.json, "dump", interrupted_write)
    assert main(["--collect"]) == 1
    assert SNAPSHOT.read_text() == "previous snapshot"
    assert list(SNAPSHOT.parent.iterdir()) == [SNAPSHOT]


@pytest.mark.parametrize(
    "args",
    [
        ["--collect", "--page-size", "0"],
        ["--collect", "--page-size", "101"],
        ["--check", "--page-size", "2"],
        ["--collect", "--check-provider"],
    ],
)
def test_invalid_options_do_not_make_requests(args, respx_mock):
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    assert not respx_mock.calls
