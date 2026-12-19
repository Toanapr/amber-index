"""Exercise Markdown packing without downloading tokenizer files in the offline suite."""

import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from main import main
from src import chunker, vector_store
from src.chunker import ChunkError, prepare_index, split_markdown
from src.config import SECTION_IDS, YOUTUBE_ARTICLE_ID
from src.markdown import write_articles
from src.scraper import Article, Collection

HEADER = "# Guide\n\nArticle URL: https://example.org/guide\n\n"


@pytest.fixture(autouse=True)
def character_budget(monkeypatch):
    # A deterministic one-character tokenizer makes precise boundaries easy to assert.
    monkeypatch.setattr(chunker, "token_count", len)


def test_sibling_sections_share_a_parent_and_repeat_the_full_context_on_a_new_part():
    body = "## Settings\n\n### First\n\none\n\n### Next\n\ntwo\n\n### Last\n\nthree\n"
    limit = len(HEADER + body.split("\n\n### Last")[0] + "\n")
    parts = split_markdown(HEADER + body, limit=limit, overlap=0)
    assert parts == (
        HEADER + "## Settings\n\n### First\n\none\n\n### Next\n\ntwo\n",
        HEADER + "## Settings\n\n### Last\n\nthree\n",
    )
    assert len(parts[0]) == limit


def test_overlap_carries_only_complete_trailing_blocks_within_the_budget():
    prefix = HEADER + "## Setup\n\n"
    body = "1. Open Assets\n2. Choose Apps\n\nYouTube\n\nPaste the video URL and save.\n"
    parts = split_markdown(prefix + body, limit=len(prefix) + 40, overlap=7)
    assert len(parts) == 2
    assert parts[0] == prefix + "1. Open Assets\n2. Choose Apps\n\nYouTube\n"
    assert parts[1] == prefix + "YouTube\n\nPaste the video URL and save.\n"
    assert split_markdown(prefix + body, limit=len(prefix) + 40, overlap=6)[1] == (
        prefix + "Paste the video URL and save.\n"
    )


def test_fenced_heading_stays_code_and_oversize_fences_keep_indentation():
    lines = ["## Not a heading", "    do_work()", "    next_step()", "    return result"]
    prefix = HEADER + "## Examples\n\n"
    body = "```python\n" + "\n".join(lines) + "\n```\n"
    limit = len(prefix) + 46
    parts = split_markdown(prefix + body, limit=limit, overlap=0)
    assert len(parts) > 1
    assert all(len(p) <= limit and p.startswith(prefix + "```python\n") for p in parts)
    assert all(p.endswith("\n```\n") for p in parts)
    assert [line for p in parts for line in p[len(prefix) :].splitlines()[1:-1]] == lines


def test_long_script_stays_under_its_own_subheading_between_siblings():
    parent = HEADER + "## Player\n\n"
    intro = "### Connect\n\n" + "Pair the screen. " * 3 + "Save."
    lines = ["## Play in order", *(f"    play('clip-{i}')" for i in range(16))]
    script = "### Startup\n\n```python\n" + "\n".join(lines) + "\n```"
    ending = "### Playback\n\n" + "Check the playlist. " * 3 + "Done."
    markdown = parent + "\n\n".join([intro, script, ending]) + "\n"
    limit = len(parent + ending + "\n")
    parts = split_markdown(markdown, limit=limit, overlap=0)

    assert len(parts) > 3
    assert all(len(part) <= limit and part.startswith(parent) for part in parts)
    assert parts[0] == parent + intro + "\n" and parts[-1] == parent + ending + "\n"
    prefix = parent + "### Startup\n\n```python\n"
    suffix = "\n```\n"
    restored = []
    for part in parts[1:-1]:
        assert part.startswith(prefix) and part.endswith(suffix)
        restored.extend(part[len(prefix) : -len(suffix)].splitlines())
    assert restored == lines


def test_oversize_table_repeats_header_and_keeps_each_row_intact():
    table = "| Name | ID |\n| --- | --- |\n"
    rows = [f"| Device {i} | {i} |" for i in range(10)]
    limit = len(HEADER + table) + 40
    parts = split_markdown(HEADER + table + "\n".join(rows), limit=limit, overlap=0)
    assert len(parts) > 1
    assert all(len(p) <= limit and p.startswith(HEADER + table) for p in parts)
    assert [line for part in parts for line in part[len(HEADER + table) :].splitlines()] == rows
    with pytest.raises(ChunkError, match="table row"):
        split_markdown(HEADER + table + "| " + "x" * 80 + " | 1 |", limit=limit, overlap=0)


def test_single_long_unicode_line_loses_no_characters():
    text = "OptiSigns 😀 áç中 " * 30 + "☆" * 100
    parts = split_markdown(HEADER + text, limit=95, overlap=0)
    assert len(parts) > 1 and all(len(p) <= 95 for p in parts)
    assert "".join(p[len(HEADER) : -1] for p in parts) == text


@pytest.mark.parametrize(
    ("markdown", "limit", "overlap"),
    [
        ("# Missing URL\n\nBody", 100, 0),
        (HEADER + "---\n", 100, 0),
        (HEADER + "## Heading\n\nBody", len(HEADER), 0),
        (HEADER + "Body", 100, 100),
        (HEADER + "Body", 100, -1),
    ],
)
def test_invalid_input_fails_before_upload(markdown, limit, overlap):
    with pytest.raises(ChunkError):
        split_markdown(markdown, limit=limit, overlap=overlap)


@pytest.fixture
def collection(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTICLE_DIR", str(tmp_path))
    monkeypatch.setattr(chunker, "MIN_ARTICLES", 1)
    monkeypatch.setattr(chunker, "SECTION_IDS", SECTION_IDS[:1])
    article = Article(
        id=YOUTUBE_ARTICLE_ID,
        title="How to use YouTube",
        body="<h2>Steps</h2><p>Choose Apps</p>" + "<p>More details.</p>" * 120,
        html_url=f"https://support.optisigns.com/hc/en-us/articles/{YOUTUBE_ARTICLE_ID}-Help",
        updated_at="2026-01-01T12:00:00Z",
        section_id=SECTION_IDS[0],
    )
    Collection([article], pages=1, filtered=0, duplicates=0).save(tmp_path / "zendesk.json")
    return write_articles([article], tmp_path)[0]


def test_index_preparation_hashes_complete_file_and_each_part_without_changing_it(collection):
    original = collection.read_bytes()
    (collection.parent / "unmanaged.md").write_text("Ignore this file.")
    (article,) = prepare_index(collection.parent)
    assert collection.read_bytes() == original
    assert article.content_hash == sha256(original).hexdigest()
    assert len(article.parts) > 1
    for position, part in enumerate(article.parts, 1):
        assert len(part) <= 800
        assert part.startswith(
            f"# How to use YouTube\n\nArticle URL: {article.source_url}\n\n## Steps"
        )
        assert article.metadata(position) == {
            "article_id": str(YOUTUBE_ARTICLE_ID),
            "source_url": article.source_url,
            "managed_by": "amber-index",
            "content_hash": article.content_hash,
            "part_hash": sha256(part.encode()).hexdigest(),
            "chunk_index": str(position),
            "chunk_count": str(len(article.parts)),
        }


@pytest.mark.parametrize(
    "problem", ["missing", "symlink", "modified", "sections", "count", "guide"]
)
def test_invalid_batch_never_reaches_gemini(collection, monkeypatch, problem):
    monkeypatch.setenv("API_KEY", "test-only")
    connect = Mock()
    monkeypatch.setattr(vector_store, "gemini_client", connect)
    if problem == "missing":
        collection.unlink()
    elif problem == "symlink":
        other = collection.rename(collection.with_suffix(".copy"))
        collection.symlink_to(other)
    elif problem == "modified":
        collection.write_text("Local notes")
    elif problem == "sections":
        monkeypatch.setattr(chunker, "SECTION_IDS", SECTION_IDS)
    elif problem == "count":
        monkeypatch.setattr(chunker, "MIN_ARTICLES", 30)
    else:
        monkeypatch.setattr(chunker, "YOUTUBE_ARTICLE_ID", 123)
    assert main(["--index"]) == 1
    connect.assert_not_called()


def test_dry_run_needs_no_key_and_does_not_connect(collection, monkeypatch, capsys):
    connect = Mock()
    monkeypatch.setattr(vector_store, "gemini_client", connect)
    (article,) = prepare_index(collection.parent)
    assert main(["--index", "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "dry_run": True,
        "articles": 1,
        "planned_parts": len(article.parts),
        "estimated_tokens": sum(map(len, article.parts)),
        "max_part_tokens": max(map(len, article.parts)),
    }
    for args in (["--index"], ["--dry-run"], ["--check", "--dry-run"]):
        with pytest.raises(SystemExit):
            main(args)
    connect.assert_not_called()


def test_heading_only_sections_survive_before_a_sibling():
    body = "## Product\n\n### Overview\n\n### Settings\n\nSelect Apps.\n"
    assert split_markdown(HEADER + body) == (HEADER + body,)


def test_metadata_positions_are_one_based(collection):
    (article,) = prepare_index(collection.parent)
    for invalid in (0, -1, len(article.parts) + 1):
        with pytest.raises(ValueError, match="Part index"):
            article.metadata(invalid)
