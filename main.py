"""Collect, convert and index Zendesk articles, or verify setup and retrieval."""

import argparse
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryFile
from time import monotonic
from uuid import uuid4

from src.config import Settings, load_settings


def run_collection(article_dir: Path, page_size: int) -> int:
    from src.scraper import CollectionError, collect_articles

    path = article_dir / "zendesk.json"
    try:
        collection = collect_articles(page_size=page_size)
        collection.save(path)
    except CollectionError as exc:
        print(f"Collection failed: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Could not save the collection ({type(exc).__name__}): {path}", file=sys.stderr)
        return 1
    print(
        f"fetched={len(collection.articles)} pages={collection.pages} "
        f"filtered={collection.filtered} duplicates={collection.duplicates} snapshot={path}"
    )
    return 0


def run_conversion(article_dir: Path) -> int:
    from src.markdown import ConversionError, write_articles
    from src.scraper import CollectionError, load_snapshot

    snapshot = article_dir / "zendesk.json"
    if not snapshot.is_file():
        print(f"Missing {snapshot}. Run --collect first.", file=sys.stderr)
        return 1
    try:
        articles = load_snapshot(snapshot)
        paths = write_articles(articles, article_dir)
    except (CollectionError, ConversionError) as exc:
        print(f"Conversion failed: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Conversion failed ({type(exc).__name__}) in {article_dir}", file=sys.stderr)
        return 1
    print(f"articles={len(articles)} markdown_files={len(paths)} directory={article_dir}")
    return 0


def run_index(settings: Settings, *, dry_run: bool) -> int:
    from src.chunker import ChunkError, prepare_index, token_count
    from src.indexer import index_articles
    from src.markdown import ConversionError
    from src.scraper import CollectionError
    from src.vector_store import collection_store, gemini_client

    started = monotonic()
    timestamp = datetime.now(UTC).isoformat(timespec="seconds")
    try:
        articles = prepare_index(settings.article_dir)
    except (ChunkError, ConversionError, CollectionError) as exc:
        print(f"Index preparation failed: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print("Missing snapshot. Run --collect and --convert first.", file=sys.stderr)
        return 1
    if dry_run:
        sizes = [token_count(text) for article in articles for text in article.parts]
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "articles": len(articles),
                    "planned_parts": len(sizes),
                    "estimated_tokens": sum(sizes),
                    "max_part_tokens": max(sizes),
                }
            )
        )
        return 0

    with gemini_client(settings.api_key) as client:
        store = collection_store(client, settings.vector_store_id, create=True)
        report = index_articles(client, store, articles)
    print(
        json.dumps(
            {
                "run_id": str(uuid4()),
                "time_utc": timestamp,
                "store_id": store,
                **asdict(report),
                "duration_s": round(monotonic() - started, 2),
            }
        )
    )
    return int(bool(report.failed) or not report.inventory_verified)


def run_provider(settings: Settings, args: argparse.Namespace) -> int:
    from src.provider_check import check_index, check_provider
    from src.vector_store import StoreError

    action = "Index" if args.index else "Provider check"
    try:
        if args.index:
            return run_index(settings, dry_run=args.dry_run)
        if args.check_index or args.studio_query is not None:
            check_index(settings, args.studio_query)
        else:
            check_provider(settings.api_key, args.sample_query)
    except StoreError as exc:
        print(f"{action} failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # SDK errors and signed upload URLs can include credentials. Never print the raw response.
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        status = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
        if code == 429:
            hint = "Check Gemini rate limits before retrying."
        elif code in (400, 401, 403):
            hint = "Check API_KEY and the project's Gemini access."
        else:
            hint = "Check the input files, network and Gemini configuration."
        print(f"{action} failed ({status}). {hint}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare help articles or check Amber Index.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="Check local setup offline, without a key."
    )
    mode.add_argument(
        "--collect", action="store_true", help="Save public Zendesk articles without a Gemini key."
    )
    mode.add_argument(
        "--convert",
        action="store_true",
        help="Convert the saved Zendesk snapshot to Markdown offline.",
    )
    mode.add_argument(
        "--index", action="store_true", help="Index the validated Markdown files in Gemini."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate --index inputs and count parts without Gemini.",
    )
    parser.add_argument(
        "--page-size", type=int, help="Zendesk page size for --collect (1 to 100, default 100)."
    )
    mode.add_argument(
        "--check-provider",
        action="store_true",
        help="Upload or reuse the YouTube sample and check Gemini's answer and citation.",
    )
    mode.add_argument(
        "--check-index",
        action="store_true",
        help="Check the YouTube citation and an unrelated question against the full store.",
    )
    mode.add_argument(
        "--studio-query",
        metavar="QUESTION",
        help="Return cited passages from the full collection for AI Studio function calling.",
    )
    mode.add_argument(
        "--sample-query",
        metavar="QUESTION",
        help="Return cited passages from the existing test store for AI Studio function calling.",
    )
    args = parser.parse_args(argv)
    for option in ("studio_query", "sample_query"):
        question = getattr(args, option)
        if question is not None and not question.strip():
            parser.error(f"--{option.replace('_', '-')} requires a nonblank question.")
    if args.page_size is not None and (not args.collect or not 1 <= args.page_size <= 100):
        parser.error("--page-size requires --collect and a value between 1 and 100.")
    if args.dry_run and not args.index:
        parser.error("--dry-run requires --index.")

    try:
        settings = load_settings()
        if args.collect:
            return run_collection(settings.article_dir, args.page_size or 100)
        if args.convert:
            return run_conversion(settings.article_dir)
        if not args.check and not args.dry_run and not settings.api_key:
            parser.error("Set API_KEY in the environment or .env, or run with --check.")
        if (
            args.index
            or args.check_provider
            or args.check_index
            or args.studio_query
            or args.sample_query
        ):
            return run_provider(settings, args)

        settings.article_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryFile(dir=settings.article_dir) as probe:
            probe.write(b"ok")
    except OSError as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        return 1

    print(f"Ready to write articles to {settings.article_dir}.")
    print("Local checks passed. No network requests were made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
