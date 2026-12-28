from __future__ import annotations

import pytest

from job_digest.wingman.questions import CollectedQuestion
from job_digest.wingman.web.html_form import parse_form
from job_digest.wingman.web.inputs import read_input


def only(html: str) -> CollectedQuestion:
    questions = parse_form(html).questions
    assert len(questions) == 1, questions
    return questions[0]


@pytest.mark.parametrize(
    "html",
    [
        '<label for="a">City</label><input id="a">',
        '<input id="a"><label for="a">City</label>',
        "<label>City <input></label>",
        '<input aria-label="City">',
        '<span id="l">City</span><input aria-labelledby="l">',
        '<input placeholder="City">',
    ],
)
def test_label_sources(html: str) -> None:
    question = only(f"<form>{html}</form>")
    assert (question.label, question.field_type) == ("City", "text")


def test_select_options_drop_the_placeholder() -> None:
    question = only(
        '<label for="s">Visa?</label><select id="s">'
        '<option value="Select an option">Select an option</option>'
        '<option value="y">Yes</option><option value="n">No</option></select>'
    )
    assert question.field_type == "select"
    assert question.options == ["Yes", "No"]


def test_radio_group_is_one_question() -> None:
    question = only(
        "<fieldset><legend>Relocate?</legend>"
        '<input type="radio" id="y" name="r" required><label for="y">Yes</label>'
        '<input type="radio" id="n" name="r"><label for="n">No</label></fieldset>'
    )
    assert (question.label, question.field_type) == ("Relocate?", "radio")
    assert question.options == ["Yes", "No"]
    assert question.required is True


def test_lone_checkbox() -> None:
    question = only('<input type="checkbox" id="c"><label for="c">I agree</label>')
    assert (question.label, question.field_type, question.options) == (
        "I agree",
        "checkbox",
        [],
    )


@pytest.mark.parametrize(
    "html",
    [
        "<label>First name <input required></label>",
        '<label>First name <input aria-required="true"></label>',
        "<label>First name * <input></label>",
        '<label>First name<span aria-hidden="true">*</span> <input></label>',
    ],
)
def test_required(html: str) -> None:
    question = only(html)
    assert (question.label, question.required) == ("First name", True)


def test_screen_reader_twin_is_not_repeated() -> None:
    question = only(
        '<label for="a"><span aria-hidden="true">Years of Python?</span>'
        '<span class="visually-hidden">Years of Python?</span></label><input id="a">'
    )
    assert question.label == "Years of Python?"


def test_non_questions_skipped_and_file_kept() -> None:
    html = (
        '<input type="hidden" name="t"><input type="submit" value="Go">'
        '<input type="button"><input type="password" aria-label="Password">'
        "<button>Next</button>"
        '<label>Resume <input type="file"></label>'
    )
    question = only(html)
    assert (question.label, question.field_type) == ("Resume", "file")


def test_filled_values_never_kept() -> None:
    result = parse_form(
        '<label>Email <input value="secret-a"></label>'
        "<label>About <textarea>secret-b</textarea></label>"
        "<label>Pick <select><option selected>secret-c</option></select></label>"
    )
    assert "secret-a" not in repr(result)
    assert "secret-b" not in repr(result)
    assert [q.label for q in result.questions] == ["Email", "About", "Pick"]


def test_script_and_style_are_not_labels() -> None:
    question = only(
        "<label><script>var a</script><style>b{}</style>City <input></label>"
    )
    assert question.label == "City"


def test_same_label_twice_gives_two_questions() -> None:
    html = "<label>City <input></label><label>City <input></label>"
    assert len(parse_form(html).questions) == 2


def test_notes() -> None:
    assert "No questions found" in parse_form("<div>hello</div>").notes
    assert any("frame" in n for n in parse_form("<iframe></iframe>").notes)
    empty = parse_form("<label>Country <select></select></label>")
    assert any("Dropdown" in n for n in empty.notes)
    bare = parse_form("<form><input></form>")
    assert any("no label" in n for n in bare.notes)


def test_pasted_html_goes_to_the_parser() -> None:
    result = read_input('  <div><input aria-label="City"></div>')
    assert [q.label for q in result.questions] == ["City"]


def radios(name: str) -> str:
    return (
        f'<label><input type="radio" name="{name}">Yes</label>'
        f'<label><input type="radio" name="{name}">No</label>'
    )


def test_several_radio_questions_in_one_section_are_not_merged() -> None:
    result = parse_form(
        f"<fieldset><legend>Screening</legend>{radios('q1')}{radios('q2')}</fieldset>"
    )
    assert result.questions == []
    assert "Some fields had no label and are not listed" in result.notes


def test_differently_named_checkboxes_are_flagged() -> None:
    boxes = "".join(
        f'<label><input type="checkbox" name="{n}">{n}</label>' for n in ("a", "b")
    )
    result = parse_form(f"<fieldset><legend>Agree</legend>{boxes}</fieldset>")
    assert result.questions[0].options == ["a", "b"]
    assert any("separate questions" in note for note in result.notes)


def test_real_options_starting_with_choose_are_kept() -> None:
    question = only(
        '<label for="s">Gender</label><select id="s">'
        "<option>Select one</option><option>Female</option>"
        "<option>Choose not to disclose</option></select>"
    )
    assert question.options == ["Female", "Choose not to disclose"]


@pytest.mark.parametrize(
    "inside",
    [
        'Country <div><div>Freedonia</div><input role="combobox"></div>',
        '<span>Country</span><div>Freedonia<input aria-haspopup="listbox"></div>',
    ],
)
def test_custom_dropdown_selection_is_not_part_of_the_question(inside: str) -> None:
    assert only(f"<label>{inside}</label>").label == "Country"
