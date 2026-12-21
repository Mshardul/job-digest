"""Collect the questions on one application form (SPEC §14.4).

The browser only fetches HTML. Parsing is a pure function per source, so tests
use fixture HTML and never launch a browser.
"""

from __future__ import annotations

import importlib
import logging
import random
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from job_digest.apply_helper.guards import (
    ALLOWED_HOSTS,
    GuardError,
    check_final_url,
    check_robots,
    host_allowed,
    jitter_seconds,
    refuse_in_actions,
)
from job_digest.apply_helper.questions import CollectedQuestion, write_questions

logger = logging.getLogger(__name__)

USER_AGENT = "JobDigest/0.1 (+https://github.com/Mshardul/job-digest)"


class SourceAdapter(Protocol):
    name: str
    host: str

    def parse(self, html: str) -> list[CollectedQuestion]:
        """Labels, field types and required flags only; never field values."""
        ...


# One entry per source, added with the terms check that lets its host in.
ADAPTERS: dict[str, SourceAdapter] = {}


def collect_questions(
    source: str,
    url: str,
    *,
    fetch_html: Callable[[str], tuple[str, str]],
    fetch_robots: Callable[[str], str | None],
    env: Mapping[str, str],
    out_dir: Path,
    sleep: Callable[[float], None],
    rng: random.Random,
    allowed: frozenset[str] = ALLOWED_HOSTS,
) -> int:
    """Run the guards, load one page, write its questions; return the count."""
    refuse_in_actions(env)
    adapter = ADAPTERS.get(source)
    if adapter is None:
        raise ValueError("unknown source")
    if not host_allowed(url, allowed):
        raise GuardError("host is not on the allowlist")
    check_robots(url, fetch_robots, USER_AGENT)
    sleep(jitter_seconds(rng))
    final_url, html = fetch_html(url)
    check_final_url(final_url, allowed)
    questions = adapter.parse(html)
    write_questions(source, questions, out_dir)
    logger.info("collected %d questions", len(questions))
    return len(questions)


def default_fetch_robots(origin: str) -> str | None:
    """Read ``<origin>/robots.txt``; None on any error or non-200 answer."""
    try:
        response = httpx.get(
            origin + "/robots.txt",
            headers={"User-Agent": USER_AGENT},
            timeout=10,
            follow_redirects=True,
        )
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    # A redirect to another host must not stand in for this site's robots.txt.
    if urlsplit(str(response.url)).netloc != urlsplit(origin).netloc:
        return None
    return response.text


def playwright_fetch(url: str) -> tuple[str, str]:
    """Open one page in a visible browser and return (final url, html)."""
    sync_api: Any = importlib.import_module("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            page = browser.new_page()
            page.goto(url)
            return str(page.url), str(page.content())
        finally:
            browser.close()
