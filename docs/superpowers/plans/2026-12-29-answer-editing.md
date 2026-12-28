---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Saving answers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans.

**Goal:** The app writes `answers.yaml` safely and reviews new and close questions.

**Architecture:** `wingman/writer.py` is the only writer of the answers file; `wingman/web/lists.py` holds one review list; `WingmanApi` serves preview and save through one endpoint so both run the same code.

**Spec:** `docs/superpowers/specs/2026-12-29-answer-editing-design.md`

## Global Constraints

- Tests use temporary sample files only; nothing reads `private/`.
- No answer text in logs or error messages.
- One new dependency: `ruamel.yaml`.
- Plain JavaScript, no `innerHTML`, styles only as named values.

## Review Focus

- A write that fails or produces an invalid file: the original is untouched.
- Comments, quoting and indentation of an existing file after a save.
- Saving for a profile must not overwrite the default answer, and the reverse.
- Typed text lost by a reload, tab switch or redraw.
- Old `accepted.yaml`, `rejected.yaml` and `unmatched.yaml` content lost or duplicated.

### Task 1: Writer
**Files:** `wingman/writer.py`, `tests/unit/wingman/test_writer.py`
**Produces:** `change_answers(path, changes: list[Change], write: bool) -> str` (YAML of the changed entries); changes `AddVariant`, `SetAnswer`, `AddEntry`.
- [ ] Failing tests, implement, pass.

### Task 2: Review list and API
**Files:** `wingman/web/lists.py`, `review.py`, `api.py` and their tests
**Produces:** `GET /api/pairs`, `GET /api/entries`, `POST /api/decide`, `POST /api/save {changes, write}`; rows gain `from_profile`.
- [ ] Failing tests, implement, pass.

### Task 3: Page
**Files:** `web/widgets.js` (new), `web/tabs/*`, `web/shell.html`, `web/base.css`, `web/page.py`, `tests/unit/web/test_page.py`
- [ ] Failing tests, implement, pass.

### Task 4: Docs and checks
- [ ] WINGMAN, SPEC, SECURITY, DECISIONS, ARCHITECTURE, HOWTO, PLAN, CHANGELOG; browser check with sample files; `make check`; fresh review.
