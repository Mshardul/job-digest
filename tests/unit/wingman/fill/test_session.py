from __future__ import annotations

import importlib
import sys

import pytest


def test_session_module_imports_without_playwright(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    monkeypatch.delitem(sys.modules, "job_digest.wingman.fill.session", raising=False)
    module = importlib.import_module("job_digest.wingman.fill.session")
    assert hasattr(module, "Browser")
    assert hasattr(module, "PlaywrightBrowser")


def test_refuses_to_start_in_github_actions() -> None:
    from job_digest.wingman.fill.session import PlaywrightBrowser, SessionError

    browser = PlaywrightBrowser(env={"GITHUB_ACTIONS": "true"})
    with pytest.raises(SessionError, match="GitHub Actions"):
        browser.start()


def test_missing_playwright_mentions_uv_sync_group_fill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from job_digest.wingman.fill.session import PlaywrightBrowser, SessionError

    def _fail_import(name: str) -> object:
        raise ModuleNotFoundError(f"No module named {name!r}")

    monkeypatch.setattr(importlib, "import_module", _fail_import)
    browser = PlaywrightBrowser(env={})
    with pytest.raises(SessionError, match="uv sync --group fill"):
        browser.start()
