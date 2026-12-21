"""Entry point: ``uv run --group collect python -m job_digest.apply_helper.collect``."""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
import time
from pathlib import Path

from job_digest.apply_helper.collector import (
    collect_questions,
    default_fetch_robots,
    playwright_fetch,
)
from job_digest.apply_helper.guards import GuardError

PRIVATE_QUESTIONS_DIR = Path("private") / "questions"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collect the questions on one application form."
    )
    parser.add_argument("source", help="source name, as registered in ADAPTERS")
    parser.add_argument("url", help="the form page to read (one page per run)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        count = collect_questions(
            args.source,
            args.url,
            fetch_html=playwright_fetch,
            fetch_robots=default_fetch_robots,
            env=os.environ,
            out_dir=PRIVATE_QUESTIONS_DIR,
            sleep=time.sleep,
            rng=random.Random(),
        )
    except (GuardError, ValueError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1
    print(
        f"Wrote {count} questions to {PRIVATE_QUESTIONS_DIR / (args.source + '.yaml')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
