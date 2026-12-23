"""Browser seam and Playwright-backed headed session."""

from __future__ import annotations

import importlib
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

from job_digest.wingman.fill.blockers import PageState
from job_digest.wingman.guards import GuardError
from job_digest.wingman.humanizer import Backspace, Key, Pause, TypeAction

FieldType = Literal["text", "textarea", "select", "radio", "checkbox", "file", "other"]


class SessionError(GuardError):
    """The browser session cannot start in this environment."""


@dataclass(frozen=True)
class FormField:
    id: str
    label: str
    field_type: FieldType
    required: bool
    options: tuple[str, ...] = ()


class Browser(Protocol):
    """Minimal browser seam used by the runner; deliberately has no submit method."""

    def open(self, url: str) -> None: ...

    def page_state(self) -> PageState: ...

    def fields(self) -> Sequence[FormField]: ...

    def type_text(self, field: FormField, action: TypeAction) -> None: ...

    def select_option(self, field: FormField, label: str) -> None: ...

    def read_value(self, field: FormField) -> str: ...

    def screenshot(self) -> bytes: ...

    def dom(self) -> str: ...


class PlaywrightBrowser:
    """Headed Chromium with an ephemeral profile and a single tab."""

    def __init__(self, *, env: Mapping[str, str] | None = None) -> None:
        self._env: Mapping[str, str] = os.environ if env is None else env
        self._playwright_cm: Any = None
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._expected_host: str | None = None

    def start(self) -> None:
        if self._env.get("GITHUB_ACTIONS") == "true":
            raise SessionError("form filling never runs in GitHub Actions")
        try:
            sync_api: Any = importlib.import_module("playwright.sync_api")
        except (ModuleNotFoundError, ImportError):
            raise SessionError(
                "Playwright is not installed; run `uv sync --group fill`"
            ) from None
        self._playwright_cm = sync_api.sync_playwright()
        self._playwright = self._playwright_cm.__enter__()
        try:
            self._browser = self._playwright.chromium.launch(headless=False)
            # Ephemeral context keeps login for this run and saves nothing on exit.
            self._context = self._browser.new_context()
            self._page = self._context.new_page()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._context is not None:
            self._context.close()
            self._context = None
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._playwright_cm is not None:
            self._playwright_cm.__exit__(None, None, None)
            self._playwright_cm = None
            self._playwright = None
        self._page = None

    def __enter__(self) -> PlaywrightBrowser:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _require_page(self) -> Any:
        if self._page is None:
            raise SessionError("browser session has not been started")
        return self._page

    def open(self, url: str) -> None:
        page = self._require_page()
        self._expected_host = (urlsplit(url).hostname or "").lower() or None
        page.goto(url)

    def page_state(self) -> PageState:
        page = self._require_page()
        host = (urlsplit(str(page.url)).hostname or "").lower()
        tab_count = len(self._context.pages) if self._context is not None else 1
        redirected = bool(
            self._expected_host is not None and host and host != self._expected_host
        )
        return PageState(
            url_host=host,
            title=str(page.title()),
            tab_count=tab_count,
            redirected_off_host=redirected,
        )

    def fields(self) -> Sequence[FormField]:
        return ()

    def type_text(self, field: FormField, action: TypeAction) -> None:
        page = self._require_page()
        locator = page.locator(f'[id="{field.id}"]')
        locator.focus()
        if action.delay_ms > 0:
            time.sleep(action.delay_ms / 1000.0)
        if isinstance(action, Key):
            page.keyboard.type(action.char)
        elif isinstance(action, Backspace):
            page.keyboard.press("Backspace")
        elif isinstance(action, Pause):
            return

    def select_option(self, field: FormField, label: str) -> None:
        page = self._require_page()
        page.locator(f'[id="{field.id}"]').select_option(label=label)

    def read_value(self, field: FormField) -> str:
        page = self._require_page()
        return str(page.locator(f'[id="{field.id}"]').input_value())

    def screenshot(self) -> bytes:
        page = self._require_page()
        return bytes(page.screenshot())

    def dom(self) -> str:
        page = self._require_page()
        return str(page.content())
