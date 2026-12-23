"""Pure blocker detection for form-filling pages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

BlockerKind = Literal[
    "captcha",
    "login",
    "unusual_activity",
    "unexpected_page",
    "unanswered_required",
    "mismatch",
]


@dataclass(frozen=True)
class PageState:
    url_host: str
    title: str
    has_captcha: bool = False
    needs_login: bool = False
    is_unusual_activity: bool = False
    tab_count: int = 1
    unexpected_modal: bool = False
    redirected_off_host: bool = False
    unanswered_required: tuple[str, ...] = ()


@dataclass(frozen=True)
class Blocker:
    kind: BlockerKind
    detail: str = ""
    labels: tuple[str, ...] = ()


def detect_blocker(state: PageState) -> Blocker | None:
    """Return the highest-priority blocker for ``state``, or None."""
    # Login always wins so the owner is prompted to sign in first.
    if state.needs_login:
        return Blocker(kind="login", detail="login required")
    if state.has_captcha:
        return Blocker(kind="captcha", detail="captcha detected")
    if state.is_unusual_activity:
        return Blocker(kind="unusual_activity", detail="unusual activity check")
    reasons: list[str] = []
    if state.tab_count > 1:
        reasons.append("second tab")
    if state.unexpected_modal:
        reasons.append("unexpected modal")
    if state.redirected_off_host:
        reasons.append("redirected off host")
    if reasons:
        return Blocker(kind="unexpected_page", detail=", ".join(reasons))
    if state.unanswered_required:
        return Blocker(
            kind="unanswered_required",
            detail=", ".join(state.unanswered_required),
            labels=state.unanswered_required,
        )
    return None
