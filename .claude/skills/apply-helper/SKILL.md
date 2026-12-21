---
name: apply-helper
description: Use when the owner wants help answering a job application form. Matches the form's questions to prepared answers in private/answers.yaml. Never fills or submits a form.
---

# Apply helper

Reads only `private/answers.yaml` (format: docs/SPEC.md §14.3). Never reads `.env`, `profile.yaml` or the database. Does nothing in CI.

1. The owner pastes the form's questions as text, or a screenshot they took. Never fetch a URL.
2. For each question, find the entry whose `question` or `variants` mean the same thing. If the owner names a profile and the entry has a `profiles` override for it, use that answer; otherwise use `answer`.
3. Print each question with its answer as plain text to copy. For a `narrative` entry say it is a base answer to adapt.
4. For a question with no match, say "no match", ask the owner for the answer and its kind (fact, choice or narrative), then append a new entry (id in kebab-case, `question`, `kind`, `answer`, `seen_on`) to `private/answers.yaml`. If a question is a rewording of an entry, add it to that entry's `variants` instead.
5. Never fill a page, click submit, log in or send anything. The owner submits.
