---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Shared frame Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans.

**Goal:** All three tabs use one list-and-details frame.

**Architecture:** `web/frame.js` owns the table, sorting, paging, selection and the one panel; each tab script only describes its columns, detail and overview. `web/base.css` holds every value as a named token.

**Spec:** `docs/superpowers/specs/2026-12-29-shared-frame-design.md`

## Global Constraints

- Standard library server, plain JavaScript, no build step, no new dependency.
- No `innerHTML`; Content-Security-Policy unchanged.
- Existing behaviour of the three tabs is kept unless the spec changes it.

## Review Focus

- A note or edited answer being typed while the table redraws or the page turns: not lost.
- Bulk change that partly fails or names a job that was not sent: nothing misreported.
- Stepping or selection after a filter removes the row: no stale row in the panel.
- Small window: panel can be opened and closed; remembered large-window setting unchanged.
- Empty list on each tab: no error, buttons off.

### Task 1: Bulk endpoint

**Files:** `src/job_digest/tracker/api.py`, `tests/unit/tracker/test_api.py`

**Produces:** `POST /api/bulk` with `{"items": [{"user_id", "profile_id", "job_id"}], "status": str}` or `{..., "verdict": "good"|"bad"}`; replies `{"rows", "statuses"}` for the jobs touched.

- [ ] Failing tests: status written once per job; verdict once per item; any unsent item gives 404 and writes nothing; bad body, both or neither field, empty or over 1000 items give 400.
- [ ] Implement; run `uv run pytest tests/unit/tracker -q`.

### Task 2: Frame, styles and the three tabs

**Files:** `web/frame.js` (new), `web/base.css`, `web/base.js`, `web/shell.html`, `web/page.py`, `web/tabs/*`, `tests/unit/web/test_page.py`

**Produces:** `frame(tab, config)` returning `{show(rows), redraw(), selected(), chosen}`; `config` has `columns`, `checks`, `overview(rows)`, `title(row)`, `detail(row)`, `empty`.

- [ ] Failing tests: one `<aside id="side">` outside `main`; one edge button per pane; no literal size or colour outside `:root` and at-rule conditions; rows picker offers 10, 25, 50, 100; "Find answers"; column labels say "Match"; only `frame.js` builds tables.
- [ ] Implement; run `uv run pytest tests/unit/web -q`.

### Task 3: Docs and browser check

**Files:** `docs/SPEC.md` §13.1, `docs/WINGMAN.md` §5.1, `docs/HOWTO.md`, `CHANGELOG.md`

- [ ] Update wording to the spec above.
- [ ] Browser check with sample data only: each tab's table, panel, stepping, rows picker, bulk change, narrow and short windows, no console errors.
- [ ] `make check`.
