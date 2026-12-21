"""Guards for the question collector (SPEC §14.4). No network code lives here."""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

# Never fetched, even if someone adds it to the allowlist: its terms forbid
# automated tools and its robots.txt disallows /apply (SPEC §4).
DENIED_HOSTS: frozenset[str] = frozenset({"himalayas.app"})

# A host joins this set only after the ARCHITECTURE §3.3 terms check, recorded
# in SPEC §14.4. Empty until the first source adapter is added.
ALLOWED_HOSTS: frozenset[str] = frozenset()

JITTER_MIN_SECONDS = 2.0
JITTER_MAX_SECONDS = 5.0


class GuardError(Exception):
    """A guard refused the request."""


def _host(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return parts.hostname.lower()


def _matches(host: str, entries: frozenset[str]) -> bool:
    return any(host == entry or host.endswith("." + entry) for entry in entries)


def host_allowed(url: str, allowed: frozenset[str] = ALLOWED_HOSTS) -> bool:
    host = _host(url)
    if host is None or _matches(host, DENIED_HOSTS):
        return False
    return _matches(host, allowed)


def check_final_url(final_url: str, allowed: frozenset[str] = ALLOWED_HOSTS) -> None:
    """Refuse a page that ended up off the allowlist, for example after a redirect."""
    if not host_allowed(final_url, allowed):
        raise GuardError("final page is not on the allowlist")


def check_robots(
    url: str,
    fetch_robots: Callable[[str], str | None],
    user_agent: str,
) -> None:
    """Refuse unless the site's robots.txt is readable and allows ``url``."""
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    try:
        text = fetch_robots(origin)
    except Exception:  # fail closed on any fetch problem
        raise GuardError("robots.txt could not be read") from None
    if text is None:
        raise GuardError("robots.txt could not be read")
    parser = RobotFileParser()
    parser.parse(text.splitlines())
    if not parser.can_fetch(user_agent, url):
        raise GuardError("robots.txt disallows this page")


def refuse_in_actions(env: Mapping[str, str]) -> None:
    if env.get("GITHUB_ACTIONS") == "true":
        raise GuardError("the collector never runs in GitHub Actions")


def jitter_seconds(rng: random.Random) -> float:
    return rng.uniform(JITTER_MIN_SECONDS, JITTER_MAX_SECONDS)
