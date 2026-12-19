"""Check local configuration and write access before running an import."""

import argparse
import sys
from tempfile import TemporaryFile

from src.config import load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the Amber Index environment locally.")
    parser.add_argument("--check", action="store_true", help="Allow setup without an API key.")
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
        if not args.check and not settings.api_key:
            parser.error("Set API_KEY in the environment or .env, or run with --check.")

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
