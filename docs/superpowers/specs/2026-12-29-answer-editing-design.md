---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Saving answers from the app

## Intent

The owner fills the answers file from the app instead of by hand or through an AI agent.

## Design (approved from a clickable mockup)

- **Notifications.** Float at the top right: ✕ on each, "Clear all" above. Running and failed ones stay; successful ones close after 6 seconds. Every save reports there; rows no longer carry a message line. A note that failed to save keeps a red border.
- **Jobs.** No count line above the table; the overview says how many rows a filter hides.
- **Answer form.** The panel saves the answer to the entry's default or to the chosen profile, and can remember the wording. ✓ approves the match with a preview, ✗ rejects it. Unsaved answers are not replaced without asking.
- **Match feedback.** A dropdown: undecided, approved, rejected. Holds close matches (50 to 99). Approve previews the entry and writes the wording; reject keeps it out. A rejected pair can return or become a new question.
- **New questions.** A fourth menu item with the same dropdown, for matches under 50 and questions from `unmatched.yaml`. The panel saves a new entry (all fields) or another wording of an existing one, after a preview, or discards it.
- **Entry lists** can be searched by name or stored question.
- **File writes** keep comments and layout, keep the previous file as `answers.yaml.bak`, and are refused if the result would not load.

## Calls made while building

- A row under 50 on Answer form saves as a new entry, never over the weak suggestion.
- A new entry saved from Answer form is previewed too.
- The review lists become one file, `private/review/questions.yaml`, built from the old two on first use. Old accepted pairs start as undecided, since they were never written.
