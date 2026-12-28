from __future__ import annotations

import re

from job_digest.web.page import PARTS_DIR, TABS, build_page


def page() -> str:
    return build_page().decode()


def test_menu_and_sections_follow_tab_order() -> None:
    assert re.findall(r'data-tab="(\w+)"', page()) == list(TABS)
    assert re.findall(r'<section id="tab-(\w+)"', page()) == list(TABS)


def test_every_part_is_joined() -> None:
    text = page()
    for name in ("base.css", "base.js", "widgets.js", "frame.js"):
        assert (PARTS_DIR / name).read_text("utf-8").strip() in text
    for tab in TABS:
        for suffix in ("html", "js"):
            part = (PARTS_DIR / "tabs" / f"{tab}.{suffix}").read_text("utf-8")
            assert part.strip() in text


def test_ids_are_unique() -> None:
    ids = re.findall(r'\bid="([^"]+)"', page())
    assert len(ids) == len(set(ids))


def test_styles_live_in_one_file() -> None:
    assert list(PARTS_DIR.glob("tabs/*.css")) == []
    assert page().count("<style>") == 1
    scripts = [PARTS_DIR / "frame.js", *PARTS_DIR.glob("tabs/*.js")]
    for path in scripts:
        assert ".style." not in path.read_text("utf-8"), path


def test_every_size_and_colour_is_a_named_value() -> None:
    css = (PARTS_DIR / "base.css").read_text("utf-8")
    rules = re.sub(r":root\{[^}]*\}", "", css)
    rules = re.sub(r"@(media|container)[^{]*", "", rules)
    literal = r"(?<![\w-])(?:\d*\.?\d+(?:px|rem|em|pt)\b|#[0-9a-fA-F]{3,8}\b|rgb|hsl)"
    assert re.findall(literal, rules) == []


def test_no_markup_is_built_from_data() -> None:
    assert "innerHTML" not in page()


def test_nothing_is_loaded_from_elsewhere() -> None:
    assert not re.search(r"<(script|link|img)[^>]+(src|href)=", page())


def test_every_menu_tab_has_a_short_label() -> None:
    buttons = re.findall(r"<button data-tab=[^>]*>", page())
    assert len(buttons) == len(TABS)
    assert all(re.search(r'data-short="\w+"', button) for button in buttons)


def test_each_pane_has_one_collapse_button() -> None:
    assert page().count('id="menu-toggle"') == 1
    assert page().count('id="panel-toggle"') == 1


def test_one_panel_is_shared_by_all_tabs() -> None:
    assert page().count("<aside") == 1
    assert page().index("</main>") < page().index('<aside id="side"')


def test_only_the_frame_builds_tables() -> None:
    for tab in TABS:
        for suffix in ("html", "js"):
            part = (PARTS_DIR / "tabs" / f"{tab}.{suffix}").read_text("utf-8")
            assert "<table" not in part and 'el("table"' not in part
            if suffix == "js":
                assert f'frame("{tab}"' in part


def test_rows_per_page_choices() -> None:
    assert "[10, 25, 50, 100]" in page()


def test_the_answer_button_says_what_it_does() -> None:
    assert ">Find answers</button>" in page()


def test_a_small_window_does_not_change_the_remembered_panel() -> None:
    assert 'set(!target.classList.contains("shut"), keeps())' in page()
    assert "}, () => !small.matches);" in page()


def test_a_background_reply_redraws_only_its_own_panel() -> None:
    assert "if (tab !== activeTab) return;" in page()
    assert "renderPanel()" not in page()


def test_job_columns_sort_by_the_same_keys_as_before() -> None:
    jobs = (PARTS_DIR / "tabs" / "jobs.js").read_text("utf-8")
    keys = ["sent", "profile", "title", "score", "status", "applied"]
    assert re.findall(r'key: "(\w+)", label', jobs) == keys


def test_a_closed_sheet_shows_only_its_title() -> None:
    # An id rule sets the body's display, so hiding it must name the id too.
    assert "aside.shut #panel-body{display:none}" in page()


def part(name: str) -> str:
    return (PARTS_DIR / "tabs" / name).read_text("utf-8")


def test_only_the_answer_tab_shows_first() -> None:
    hidden = re.findall(r'<section id="tab-(\w+)"[^>]*\bhidden\b', page())
    assert hidden == ["feedback", "fresh", "jobs"]


def test_every_score_column_is_called_match() -> None:
    assert 'label: "Score"' not in page()
    assert page().count('label: "Match"') == 4


def test_review_lists_filter_by_state_with_a_dropdown() -> None:
    for name in ("feedback", "fresh"):
        html = part(f"{name}.html")
        assert f'<select id="{name}-state"' in html
        assert re.findall(r'<option value="(\w+)"', html) == [
            "undecided",
            "approved",
            "rejected",
        ]


def test_new_question_is_not_an_entry_choice() -> None:
    assert '"new question"' not in page()


def test_every_answer_write_goes_through_one_place() -> None:
    assert page().count('request("/api/save"') == 2
    for name in ("answer", "feedback", "fresh"):
        assert "/api/save" not in part(f"{name}.js")
        assert "writeAnswers(" in part(f"{name}.js")


def test_notifications_can_be_cleared_one_by_one_or_all() -> None:
    assert page().count('id="toasts-clear"') == 1
    assert '"Dismiss"' in page()


def test_unsaved_answers_are_not_replaced_or_closed_silently() -> None:
    assert "beforeunload" in page()
    assert "Replace them" in part("answer.js")


def test_job_rows_carry_no_message_line() -> None:
    assert "row.message" not in part("jobs.js")
    assert 'id="job-summary"' not in page()
