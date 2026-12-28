---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Jobs Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Full-height responsive pages, sortable and paged jobs table.

**Architecture:** Page parts only; no server change.

**Tech Stack:** Plain HTML, CSS and JavaScript.

**Spec:** [docs/superpowers/specs/2026-12-29-jobs-layout-design.md](../specs/2026-12-29-jobs-layout-design.md)

## Global Constraints

No `innerHTML`, no new dependency, tab styles stay scoped, no commits.

## Review Focus

1. A note typed but not yet saved, then sort or page: it is saved, not lost.
2. A save finishes for a row that is on another page.
3. Filtering leaves fewer pages than the current one.
4. A small window opened, then enlarged: the panel returns to how it was.
5. No rows: the range reads 0 and both buttons are off.

### Task 1: Layout, sorting and pages

**Files:** `web/base.css`, `web/base.js`, `web/tabs/{answer,feedback,jobs}.css`, `web/tabs/jobs.{html,js}`; test `tests/unit/web/test_page.py`

- [ ] Failing page tests: sortable headers, pager buttons, container rules scoped.
- [ ] Implement; browser check with 120 sample rows for each Review Focus line.
- [ ] SPEC §13.1 and CHANGELOG; `make check`; fresh review.
