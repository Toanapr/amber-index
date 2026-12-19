"""Collect and convert Zendesk articles or check the local and Gemini setups."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryFile

from src.config import load_settings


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


def run_provider_check(api_key: str, studio_query: str | None) -> int:
    from src.provider_check import check_provider
    from src.vector_store import StoreError

    try:
        check_provider(api_key, studio_query)
    except StoreError as exc:
        print(f"Provider check failed: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(
            f"Provider check failed ({type(exc).__name__}). Check the sample, prompt and network.",
            file=sys.stderr,
        )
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
            hint = "Check Gemini availability and the request configuration."
        print(f"Provider check failed ({status}). {hint}", file=sys.stderr)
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
    parser.add_argument(
        "--page-size", type=int, help="Zendesk page size for --collect (1 to 100, default 100)."
    )
    mode.add_argument(
        "--check-provider",
        action="store_true",
        help="Upload or reuse the YouTube sample and check Gemini's answer and citation.",
    )
    mode.add_argument(
        "--studio-query",
        metavar="QUESTION",
        help="Return cited passages from the existing test store for AI Studio function calling.",
    )
    args = parser.parse_args(argv)
    if args.studio_query is not None and not args.studio_query.strip():
        parser.error("--studio-query requires a nonblank question.")
    if args.page_size is not None and (not args.collect or not 1 <= args.page_size <= 100):
        parser.error("--page-size requires --collect and a value between 1 and 100.")

    try:
        settings = load_settings()
        if args.collect:
            return run_collection(settings.article_dir, args.page_size or 100)
        if args.convert:
            return run_conversion(settings.article_dir)
        if not args.check and not settings.api_key:
            parser.error("Set API_KEY in the environment or .env, or run with --check.")
        if (args.check_provider or args.studio_query is not None) and settings.api_key:
            return run_provider_check(settings.api_key, args.studio_query)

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
