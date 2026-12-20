"""Check the rendered Markdown and the offline snapshot-to-files command."""

import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt

from main import main
from src.config import SECTION_IDS
from src.markdown import ConversionError, convert_article, write_articles
from src.scraper import Article

FIXTURES = Path(__file__).parent / "fixtures"
RENDERER = MarkdownIt("commonmark").enable("table")


def article(body, article_id=42):
    return Article(
        id=article_id,
        title="Video & playback",
        html_url=f"https://support.optisigns.com/hc/en-us/articles/{article_id}-Video",
        body=body,
        section_id=SECTION_IDS[0],
        updated_at="2026-12-19T01:00:00Z",
    )


def render(markdown):
    return BeautifulSoup(RENDERER.render(markdown), "html.parser")


def fixture(name):
    return article((FIXTURES / name).read_text(encoding="utf-8"))


def test_source_heading_links_lists_and_inline_code_survive_rendering():
    source = fixture("guide.html")
    md = convert_article(source)
    assert md.startswith(f"# {source.title}\n\nArticle URL: {source.html_url}\n\n")
    assert md.count("Article URL:") == 1
    html = render(md)
    assert [(h.name, h.text) for h in html.select("h1,h2,h3")] == [
        ("h1", source.title),
        ("h2", "Video setup"),
        ("h3", "Playback options"),
    ]
    assert html.select_one("ul > li > a")["href"] == "#video-setup"
    assert html.select_one("ul ul a")["href"] == "#playback-options"
    assert html.ol["start"] == "2"
    assert [a["href"] for a in html.select("ol li a")] == [
        "../guide",
        "./details?mode=one&id=2#url",
    ]
    assert [code.text for code in html.select("code")] == ["90", "1:30", "1m30s"]
    assert "Start At: 90" in html.get_text()
    assert "<your organization>" in html.get_text()
    assert html.select_one("blockquote a")["href"] == "../playback"
    assert [q.strong.text for q in html.select("blockquote")] == ["TIP", "Note:"]
    assert not html.table


def test_keep_useful_descriptions_and_exclude_volatile_markup():
    source = fixture("guide.html")
    md = convert_article(source)
    assert "Preview with Save highlighted" in md
    for unwanted in (
        "Site navigation",
        "Hidden menu",
        "Buy an upgrade",
        "trackClicks",
        "color: red",
        "unstable",
        "h_12345",
        "attachments",
        "image_12.png",
        "crawled yesterday",
        source.updated_at,
    ):
        assert unwanted not in md
    changed = (
        source.body.replace("h_12345", "h_889")
        .replace("changing", "other")
        .replace("unstable", "different")
    )
    assert convert_article(replace(source, body=changed, updated_at="2026-12-20T00:00:00Z")) == md


def test_marketing_footer_is_removed_without_losing_support_instructions():
    source = article(
        '<h2>Pair a display</h2><p>Email <a href="mailto:help@example.org">support</a> '
        "with the pairing code.</p><p>That’s all!</p>"
        '<p>If you have any additional questions, <a href="mailto:info@example.org">'
        "contact us</a>.</p>"
    )
    html = render(convert_article(source))
    assert [a["href"] for a in html.select("a")] == ["mailto:help@example.org"]
    assert "Email support with the pairing code." in html.get_text()
    assert "That’s all!" not in html.get_text() and "additional questions" not in html.get_text()


def test_stream_urls_warning_and_embed_example_render_as_text():
    md = convert_article(fixture("code.html"))
    html = render(md)
    blocks = html.select("pre > code")
    assert [b.get_text() for b in blocks] == [
        "https://example.org/a.m3u8\n\nhttps://example.org/b.m3u8\n",
        "https://webplayer.optisigns.com/\n",
        'if visible:\n    print("a  b")\n\n    print("```")\n',
        '<iframe src="https://example.org/view"></iframe>\n',
    ]
    assert blocks[2]["class"] == ["language-python"]
    assert blocks[3]["class"] == ["language-html"]
    assert html.iframe is None
    assert html.blockquote.strong.text == "IMPORTANT"
    assert html.blockquote.a["href"] == "/pricing"
    assert "Check the plan before pairing." in html.blockquote.get_text()


def test_whitespace_including_indentation_and_blank_lines_is_preserved_in_code():
    code = "\n\tfirst  line  \n\n\n    last line\n\n"
    source = article(f"<pre>{code}</pre><p>Run <code>a  b</code>.</p>")
    md = convert_article(source)
    assert render(md).pre.code.text == code
    assert "`a  b`" in md
    assert convert_article(replace(source, body=source.body.replace("\n", "\r\n"))) == md


@pytest.mark.parametrize("literal", ["  a  b  ", "  x", "x  ", "\tindented", "`name`", "x``y"])
def test_rendered_code_span_preserves_whitespace_and_backticks(literal):
    md = convert_article(article(f"<p>Run <code>{literal}</code> now.</p>"))
    assert render(md).code.text == literal


def test_table_columns_and_escaped_pipe_survive_rendering():
    html = render(convert_article(fixture("tables.html")))
    assert [[cell.text for cell in row.select("th,td")] for row in html.select("tr")] == [
        ["Permission", "Scope"],
        ["Sites.Selected", "Selected sites only"],
        ["Sites.Read.All", "Files | pages"],
        ["Canada", ""],
        ["Montréal", "Toronto"],
    ]


def test_fragments_resolve_duplicate_headings_and_preserve_non_heading_targets(caplog):
    source = article(
        '<a href="#first">First</a> <a href="#second">Second</a> '
        '<a href="#bookmark">Jump</a> <a href="#missing">Licensing</a>'
        '<h2 id="first">What you’ll need</h2><p>Start</p>'
        '<a name="second"></a><h2>What you’ll need</h2>'
        '<p id="bookmark">Here</p>'
    )
    html = render(convert_article(source))
    assert [a["href"] for a in html.select("a[href]")] == [
        "#what-youll-need",
        "#what-youll-need-1",
        "#bookmark",
    ]
    assert html.find(id="bookmark")
    assert "Licensing" in html.get_text()
    assert "Article 42" in caplog.text and "missing" in caplog.text


def test_keep_relative_paths_and_drop_active_content():
    html = render(
        convert_article(
            article(
                '<a href="../my guide(part).md#tip">Open</a> <a href="javascript:void(0)">Label</a>'
                '<iframe src="https://example.invalid/"></iframe>'
            )
        )
    )
    assert [a["href"] for a in html.select("a[href]")] == ["../my%20guide(part).md#tip"]
    assert html.iframe is None
    assert "Label" in html.get_text()


def test_offline_cli_keeps_same_title_articles_separate_and_repeatable(
    tmp_path, monkeypatch, capsys, respx_mock
):
    monkeypatch.setenv("ARTICLE_DIR", "output")
    folder = tmp_path / "output"
    folder.mkdir()
    records = [fixture("guide.html"), article("<p>Montréal</p>", 43)]
    snapshot = folder / "zendesk.json"
    snapshot.write_text(json.dumps([asdict(r) for r in records]))
    assert main(["--convert"]) == 0
    assert "articles=2 markdown_files=2" in capsys.readouterr().out
    files = {p.name: p.read_bytes() for p in folder.glob("*.md")}
    assert set(files) == {"42-video-playback.md", "43-video-playback.md"}
    assert "Montréal" in files["43-video-playback.md"].decode("utf-8")
    assert main(["--convert"]) == 0
    assert files == {p.name: p.read_bytes() for p in folder.glob("*.md")}
    assert json.loads(snapshot.read_bytes()) == [asdict(r) for r in records]
    assert not respx_mock.calls


@pytest.mark.parametrize("title", ["../../outside", "Café / écran", "動画", "long " * 100])
def test_slug_is_bounded_and_stays_under_article_directory(tmp_path, title):
    paths = write_articles([replace(article("<p>Hello</p>"), title=title)], tmp_path)
    assert paths[0].parent == tmp_path
    assert paths[0].name.startswith("42-") and paths[0].suffix == ".md"
    assert len(paths[0].name) <= 86
    assert paths[0].read_text().startswith("# " + title.strip() + "\n")


@pytest.mark.parametrize(
    "error", ["missing", "malformed", "empty", "duplicate", "bad id", "no body"]
)
def test_invalid_snapshot_never_replaces_existing_markdown(tmp_path, monkeypatch, capsys, error):
    monkeypatch.setenv("ARTICLE_DIR", str(tmp_path))
    old = tmp_path / "42-video-playback.md"
    old.write_text("previous version")
    row = asdict(article("<p>New version</p>"))
    snapshot = tmp_path / "zendesk.json"
    if error != "missing":
        snapshot.write_text(
            {
                "malformed": "{",
                "empty": "[]",
                "duplicate": json.dumps([row, row]),
                "bad id": json.dumps([row | {"id": "../bad"}]),
                "no body": json.dumps([row | {"body": "   "}]),
            }[error]
        )
    assert main(["--convert"]) == 1
    assert capsys.readouterr().err
    assert old.read_text() == "previous version"


def test_cleaning_failure_leaves_previous_batch_intact(tmp_path):
    first = article("<p>original</p>")
    [path] = write_articles([first], tmp_path)
    before = path.read_bytes()
    original_files = set(tmp_path.iterdir())
    with pytest.raises(ConversionError, match="article 43"):
        write_articles(
            [replace(first, body="<p>updated</p>"), article("<nav>Only a menu</nav>", 43)],
            tmp_path,
        )
    assert set(tmp_path.iterdir()) == original_files
    assert path.read_bytes() == before


def test_title_change_replaces_only_the_old_export_for_that_id(tmp_path):
    original = article("<p>Original</p>")
    old, missing = write_articles([original, article("<p>Other</p>", 43)], tmp_path)
    unrelated = tmp_path / "42-personal-notes.md"
    unrelated.write_text("Keep my notes")
    [new] = write_articles([replace(original, title="Renamed")], tmp_path)
    assert not old.exists()
    assert new.name == "42-renamed.md"
    assert new.read_text().startswith("# Renamed\n")
    assert missing.is_file()
    assert unrelated.read_text() == "Keep my notes"
    new.write_text("Manually edited")
    write_articles([replace(original, title="Another name")], tmp_path)
    assert new.read_text() == "Manually edited"


def test_body_headings_nest_below_the_article_title():
    source = article("<h1>Video &amp; playback</h1><h2>Start</h2>")
    html = render(convert_article(source))
    assert len(html.select("h1")) == 1
    assert html.h2.text == "Start"
    nested = render(convert_article(article("<h1>Steps</h1><h2>Open</h2>")))
    assert nested.h2.text == "Steps" and nested.h3.text == "Open"


def test_empty_headings_do_not_shift_levels_or_change_the_article_hash():
    source = article(
        "<h1><br></h1><h2>Video setup</h2><p>Sign in.</p>"
        '<h2 id="spacer">&nbsp;</h2><h3><span>\u200b</span></h3>'
        '<h4><img alt="icon.png"></h4><h5>\ufeff \u2060</h5><h2>Playback</h2><pre>## \n</pre>'
    )
    clean = article("<h2>Video setup</h2><p>Sign in.</p><h2>Playback</h2><pre>## \n</pre>")
    assert convert_article(source) == convert_article(clean)


def test_empty_heading_anchors_and_useful_image_descriptions_survive():
    source = article(
        '<p><a href="#skip">Jump</a> <a href="#named">Go</a></p>'
        '<h2 id="skip"><a name="named"></a>&nbsp;</h2>'
        '<h2><img alt="Cold weather icon"></h2><p>Choose an icon.</p>'
    )
    html = render(convert_article(source))
    assert [h.text for h in html.select("h2")] == ["Cold weather icon"]
    assert [a["href"] for a in html.select("a[href]")] == ["#cold-weather-icon"] * 2


def test_empty_heading_before_a_paragraph_keeps_its_referenced_bookmark():
    source = article('<a href="#start">Jump</a><h2 id="start">&nbsp;</h2><p>Here</p>')
    html = render(convert_article(source))
    assert not html.h2
    assert html.a["href"] == "#start"
    assert html.find(id="start")


def test_only_empty_headings_are_not_an_article():
    with pytest.raises(ConversionError, match="no content"):
        convert_article(article("<h1> </h1><h2>&nbsp;</h2><h3><br></h3>"))


@pytest.mark.parametrize("option", [["--collect"], ["--page-size", "2"], ["--check-provider"]])
def test_convert_is_an_independent_command(option, respx_mock):
    with pytest.raises(SystemExit) as exc:
        main(["--convert", *option])
    assert exc.value.code == 2
    assert not respx_mock.calls
