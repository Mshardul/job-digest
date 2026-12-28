---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Jobs Side Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** The Jobs tab gets a right panel with "why this score" and, when nothing is selected, progress and verdict counts; both panes collapse.

**Architecture:** The rows the page already loads carry the breakdown. The page computes everything else.

**Tech Stack:** Python 3.12, plain HTML, CSS and JavaScript. No new dependency.

**Spec:** [docs/superpowers/specs/2026-12-29-jobs-side-panel-design.md](../specs/2026-12-29-jobs-side-panel-design.md)

## Global Constraints

- No change to scoring, stored data or schema; no migration.
- `explain` and `feedback` stay. No charts.
- No `innerHTML`; logs carry counts only; tab styles stay scoped to their tab.
- No commits.

## Review Focus

1. A breakdown stored by older rules lacks a key: the panel shows 0, never `undefined`.
2. A job with no stored score: detail says so; it counts as band `unknown` and is left out of the average.
3. A save finishes while a job is selected: the selection stays and the counts update.
4. The filters hide every row, or the selected one: zeros and `–`, and the panel returns to the overview.
5. Browser storage is unavailable: the page still works.

### Task 1: Rows carry the breakdown

**Files:** `storage/base.py`, `storage/sqlalchemy_store.py`, `tracker/view.py`; tests `tests/integration/storage_contract.py`, `tests/unit/tracker/test_view.py`

**Interfaces:** `SentRow` gains `breakdown: dict[str, Any] | None = None`, `profile_version: int | None = None`, `evaluated_at: datetime | None = None`. `table_rows` adds `tier`, `skills`, `breakdown`, `profile_version` and `scored` (ISO date in the profile's timezone, or `None`).

- [ ] Failing tests: the view passes the fields through and dates `scored` in the profile's timezone; `sent_rows` returns the stored breakdown, version and time, and `None` for all three without an evaluation.
- [ ] Implement; run `make test-fast`.

### Task 2: Panel and collapsing panes

**Files:** `web/shell.html`, `web/base.css`, `web/base.js`, `web/tabs/jobs.{html,css,js}`; test `tests/unit/web/test_page.py`

**Interfaces:** `base.js` adds `collapsible(name, target, button, apply)`: toggles class `shut`, remembers it in `localStorage` under `job-digest-<name>`, and calls `apply(shut)`.

- [ ] Failing tests: every tab button has a `data-short` label; there is one collapse button for the menu and one for the panel; the panel is inside the Jobs tab; a `@media` rule in tab CSS scopes each selector.
- [ ] Implement as the approved mockup: rows and the score button select; bands, tiers and skills order as `feedback` does; progress counts each job once; below 900px the panel goes under the table.
- [ ] Browser check with sample data for each Review Focus line.

### Task 3: Documents

- [ ] SPEC §13.1 and §13.3, CHANGELOG, PLAN (drop "why this score" and the feedback report); run `make check`; fresh-context review; mark plan and spec done.
