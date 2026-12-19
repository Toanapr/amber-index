"""Run the local setup check or a one-article Gemini File Search check."""

import argparse
import sys
from tempfile import TemporaryFile

from src.config import load_settings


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
    parser = argparse.ArgumentParser(description="Check Amber Index configuration and retrieval.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="Check local setup offline, without a key."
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

    try:
        settings = load_settings()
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
