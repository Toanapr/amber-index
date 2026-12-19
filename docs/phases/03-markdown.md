# Phase 03 · Convert HTML to Markdown

[← Zendesk collection](02-zendesk.md) · [All phases](../../PHASES.md) · [Next → Indexing](04-vector-store.md)

**Planned time** · 01:15–02:00 · 45 minutes

Produce one readable Markdown file per article. Preserve the instructions
and their original source so a reader can follow the steps and verify them.

## Tasks

- [ ] Clean the article `body` with BeautifulSoup. Remove menus, ads, scripts,
      style tags and decorative attributes. Preserve useful image descriptions.
- [ ] Convert with `markdownify`. Keep the heading hierarchy, lists, relative
      links, internal anchors, inline code and fenced blocks. Preserve
      whitespace inside code.
- [ ] Keep rows and columns in data tables. Convert simple TIP, NOTE and
      IMPORTANT notice tables into blockquotes.
- [ ] Write UTF-8 files to `data/articles/<id>-<slug>.md`. Start with an H1 and
      `Article URL: <html_url>`. Use the public help article as the destination.
- [ ] Keep small HTML fixtures for Phase 07. Exclude crawl timestamps and
      unstable markup from the generated Markdown.

## Completion check

| Sample | What to inspect in the rendered Markdown |
| --- | --- |
| [YouTube](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns) | The table of contents reaches the correct headings. The tip and inline timestamps survive. |
| [Video Stream](https://support.optisigns.com/hc/en-us/articles/8369526604435-How-to-use-the-Video-Stream-app) | Each sample URL from the `pre` block remains on its own line. |
| [Teams Rooms](https://support.optisigns.com/hc/en-us/articles/36911639377683-How-to-Use-OptiSigns-with-Microsoft-Teams-Rooms) | The warning and code block remain readable. |

The file count matches the number of eligible IDs. Converting the same input
twice produces identical bytes. A fixture with `href="../guide"` retains its
relative target.

**Outputs** · `src/markdown.py`, the complete articles under `data/articles/`
and regression fixtures in `tests/fixtures/`.
