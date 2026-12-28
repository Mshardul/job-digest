"""Joins the shell, the shared files and one part per tab into one page."""

from __future__ import annotations

from pathlib import Path

PARTS_DIR = Path(__file__).parent
TABS = ("answer", "feedback", "fresh", "jobs")


def _read(name: str) -> str:
    return (PARTS_DIR / name).read_text(encoding="utf-8").strip()


def build_page() -> bytes:
    """Read on each call, so an edited part shows on reload."""
    css = [_read("base.css")]
    sections = [_read(f"tabs/{tab}.html") for tab in TABS]
    # Each tab runs in its own scope, so two tabs can use the same names.
    scripts = [_read(f"tabs/{tab}.js") for tab in TABS]
    shared = [_read("base.js"), _read("widgets.js"), _read("frame.js")]
    script = [*shared, *(f"(() => {{\n{part}\n}})();" for part in scripts)]
    page = _read("shell.html")
    for marker, parts in (
        ("/*CSS*/", css),
        ("<!--TABS-->", sections),
        ("/*JS*/", script),
    ):
        page = page.replace(marker, "\n".join(parts), 1)
    return page.encode()
