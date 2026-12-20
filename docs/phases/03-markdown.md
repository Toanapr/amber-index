# Phase 03 · Convert HTML to Markdown

[← Zendesk collection](02-zendesk.md) · [All phases](../../PHASES.md) · [Next → Indexing](04-vector-store.md)

**Planned time** · 01:15–02:00 · 45 minutes

**Verified on 19 Dec 2026.** The Phase 02 snapshot contained 40 articles.
The local command and a container without network access produced 40
byte-identical Markdown files. Repeating the conversion kept the same bytes.

## Tasks

- [x] Clean the article `body` with BeautifulSoup. Remove menus, ads, scripts,
      style tags and decorative attributes. Preserve useful image descriptions.
- [x] Convert with `markdownify`. Keep the heading hierarchy, lists, relative
      links, internal anchors, inline code and fenced blocks. Preserve
      whitespace inside code.
- [x] Skip empty headings after processing image descriptions. Preserve
      bookmarks and keep the levels of the remaining headings unchanged.
- [x] Keep rows and columns in data tables. Convert simple TIP, NOTE and
      IMPORTANT notice tables into blockquotes.
- [x] Write UTF-8 files to `data/articles/<id>-<slug>.md`. Start with an H1 and
      `Article URL: <html_url>`. Use the public help article as the destination.
- [x] Keep small HTML fixtures for Phase 07. Exclude crawl timestamps and
      unstable markup from the generated Markdown.

## Run the converter

Run `uv run python main.py --collect` once to create `zendesk.json`.
The [converter](../../src/markdown.py) reads it from `ARTICLE_DIR`
(default `data/articles`). Conversion uses no network or API key.

```sh
uv run python main.py --convert
uv run pytest -q tests/test_markdown.py
```

The converter keeps useful image descriptions as text and omits decorative
images and attachment URLs. It maps named anchors to Markdown heading IDs
and keeps relative paths intact. It turns HTML line breaks inside `pre`
into newlines and chooses a fence longer than any run of backticks in the
code. A code example split across formatting tags stays visible as code.

Each run validates the snapshot and stages all output before replacing
individual files. Duplicate IDs, invalid source URLs and bodies with no
usable content stop conversion with exit code 1. The local
`.markdown-files.json` records file hashes for [title changes](../../ARCHITECTURE.md#1-collect-and-normalize).

## Completion check

The manual check rendered the files with Pandoc in GitHub Flavored Markdown
mode and compared the result with the source HTML.

| Sample | Observed result |
| --- | --- |
| [YouTube](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns) | All seven contents links reached the right headings. The tip and the inline values `90`, `1:30` and `1m30s` survived. |
| [Video Stream](https://support.optisigns.com/hc/en-us/articles/8369526604435-How-to-use-the-Video-Stream-app) | Both sample URLs appeared on separate lines with the original blank line between them. |
| [Teams Rooms](https://support.optisigns.com/hc/en-us/articles/36911639377683-How-to-Use-OptiSigns-with-Microsoft-Teams-Rooms) | The IMPORTANT notice kept its pricing link and the web player URL appeared in a code block. |

Across the 40 files, all 142 internal links with source targets reached
the expected headings. The output retained 856 list items, four data tables,
59 blockquotes and three fenced code blocks. These counts describe the
tested snapshot and may change with future collections.

One source link, `#Licensing` in article `55450681344915`, had no matching
target in Zendesk. The converter kept the label as text and logged a warning.

The follow-up check used the [46-article snapshot](09-retrieval.md).
Only the YouTube Live Schedule guide changed. Its empty heading disappeared.
All 146 internal links resolved, and Python and Docker produced identical files.

The [offline tests](../../tests/test_markdown.py) render small fixtures for
[links and headings](../../tests/fixtures/guide.html), [code](../../tests/fixtures/code.html)
and [tables](../../tests/fixtures/tables.html). They also check that
`href="../guide"` retains its relative target and that equal titles yield
separate files for different IDs. Generated articles stay outside Git.
