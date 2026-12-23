from __future__ import annotations

from job_digest.wingman.fill.blockers import PageState, detect_blocker


def _state(**overrides: object) -> PageState:
    defaults: dict[str, object] = {
        "url_host": "jobs.example.com",
        "title": "Application form",
    }
    defaults.update(overrides)
    return PageState(**defaults)  # type: ignore[arg-type]


def test_no_blocker_returns_none() -> None:
    assert detect_blocker(_state()) is None


def test_captcha_detected() -> None:
    blocker = detect_blocker(_state(has_captcha=True))
    assert blocker is not None
    assert blocker.kind == "captcha"


def test_login_detected() -> None:
    blocker = detect_blocker(_state(needs_login=True))
    assert blocker is not None
    assert blocker.kind == "login"


def test_unusual_activity_detected() -> None:
    blocker = detect_blocker(_state(is_unusual_activity=True))
    assert blocker is not None
    assert blocker.kind == "unusual_activity"


def test_unexpected_page_for_second_tab_modal_or_redirect() -> None:
    for kwargs in (
        {"tab_count": 2},
        {"unexpected_modal": True},
        {"redirected_off_host": True},
    ):
        blocker = detect_blocker(_state(**kwargs))
        assert blocker is not None
        assert blocker.kind == "unexpected_page"


def test_unanswered_required_names_labels_only() -> None:
    blocker = detect_blocker(
        _state(
            title="Secret Job Title",
            unanswered_required=("Notice period", "Work authorization"),
        )
    )
    assert blocker is not None
    assert blocker.kind == "unanswered_required"
    assert blocker.labels == ("Notice period", "Work authorization")
    assert "Secret Job Title" not in blocker.detail
    assert "Notice period" in blocker.detail
    assert "Work authorization" in blocker.detail


def test_login_takes_priority_over_all_other_blockers() -> None:
    blocker = detect_blocker(
        _state(
            needs_login=True,
            has_captcha=True,
            is_unusual_activity=True,
            tab_count=3,
            unexpected_modal=True,
            redirected_off_host=True,
            unanswered_required=("Phone",),
        )
    )
    assert blocker is not None
    assert blocker.kind == "login"


def test_priority_order_for_non_login_blockers() -> None:
    assert (
        detect_blocker(
            _state(
                has_captcha=True,
                is_unusual_activity=True,
                tab_count=2,
                unanswered_required=("Phone",),
            )
        )
        is not None
    )
    captcha = detect_blocker(
        _state(
            has_captcha=True,
            is_unusual_activity=True,
            tab_count=2,
            unanswered_required=("Phone",),
        )
    )
    assert captcha is not None and captcha.kind == "captcha"

    unusual = detect_blocker(
        _state(is_unusual_activity=True, tab_count=2, unanswered_required=("Phone",))
    )
    assert unusual is not None and unusual.kind == "unusual_activity"

    unexpected = detect_blocker(_state(tab_count=2, unanswered_required=("Phone",)))
    assert unexpected is not None and unexpected.kind == "unexpected_page"
