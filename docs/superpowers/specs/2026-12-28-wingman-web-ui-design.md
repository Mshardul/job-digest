---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Wingman: local web page for answering a form

## Why

The owner wants to stop retyping the same answers. They keep the job form in one browser window and Wingman in another, copy answers across, and use each run to improve the answers file.

## Goals

- Turn a form (pasted questions, pasted HTML or a link) into a list of questions with prepared answers.
- Copy any answer in one click, edited or not.
- Collect match feedback so the answers file gets better.

## Not goals

- Filling or submitting forms. The fill core stays in the repository, unused for now.
- Saving edited answers, or editing the answers file from the page.
- Hosting, accounts or remote access.
- Application tracking and tailored text.

## Approaches

| Approach | Trade-off |
|---|---|
| Paste plus one link reader (picked) | Works on any form from the start; link reading grows one platform at a time |
| Link only | Nothing works until a reader exists; login and multi-step forms never do |
| Form filling first | Less copying; needs an adapter per platform and types into real sites |

## Input

One box, three kinds of input, detected automatically.

| Input | How it is read |
|---|---|
| Questions as text | One per line, as `job-digest answer` does |
| HTML copied from the developer tools | Parsed locally for labels, field types, required flags and options. Nothing is fetched, so no terms check applies. Works for login and multi-step forms, one step at a time |
| Form link | Fetched once, then read by the same parser. Greenhouse only at first |

- The parser never keeps a field's pre-filled value.
- Pasted HTML is data: it is never rendered or run, and every extracted label is escaped on screen.
- Known limits of pasted HTML: options of custom dropdowns may be missing until opened, and a form inside an iframe must be copied from inside the frame. The page says so when it finds no questions or meets an iframe.
- Links pass the collector guards: allowed host, robots.txt, final address, jitter. Himalayas stays denied. The Greenhouse terms finding is recorded before the reader is built. Greenhouse's public job API may return the questions without reading the page; check this first. MyGreenhouse is never used.

## Review page

A profile picker, then one compact row per question, in form order.

- **Closed row:** the question and a copy icon, which copies what the answer box holds (edited or not). The left edge is coloured when the match is unsure or missing.
- **Opened row:** the closest stored question or variant; a score chip showing the number only, its colour giving the status; a tick and a cross; the options if any, with the matched one highlighted; a large editable answer box.

A score below the match line still shows the closest answer, marked as unsure. With no words in common there is no closest entry and the box is empty. An exact match has no tick or cross.

## Feedback lists

One table on a second view, filtered by All, Accepted or Rejected. Columns: checkbox, question, entry (a picker), score, list. Files live under `private/`, without repeats, and hold question wording, entry id and score, never an answer.

- **Accepted** (tick): candidates to add as variants.
- **Rejected** (cross, and every question with no closest entry): need attention. Picking an entry moves the row to Accepted.

Actions on checked rows: **Copy for AI** (a short instruction plus the rows, to paste to an AI agent), **Move to other list**, **Remove**. A row drops off once its question matches exactly. The page never writes `answers.yaml`; the file is re-read on each review.

## Safety

- The server listens on `127.0.0.1` only, checks the `Host` header and requires a per-run token, so other web pages cannot read the answers.
- It refuses to start when `GITHUB_ACTIONS=true`. Logs carry counts only.

## Builder's calls

- Web server and page: Python standard library, no new dependency.
- Command name, layout, file formats and error wording.

## Order of work

1. Spec changes in WINGMAN (scope, link reading, showing unsure answers, the lists) and DECISIONS; update PLAN.
2. Web page with pasted text.
3. Feedback lists.
4. HTML parser.
5. Greenhouse link reader.
