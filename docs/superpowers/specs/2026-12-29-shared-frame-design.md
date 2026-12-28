---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# One frame for all three tabs

## Intent

The three tabs look and behave differently. The owner wants one frame: menu on the left, a list in the middle, details on the right.

## Design (approved from a clickable mockup)

- **Panes.** The menu and one details panel are shared. Each has a round collapse button on its border. The panel shows the tab's overview, or the selected row.
- **Table.** Sortable headers; a bottom bar with the range, rows per page (10, 25, 50, 100; 50 at first; kept per tab), Prev and Next. A click on a row or its main text selects it.
- **Stepping.** The panel has Prev, position and Next, following the table's order and turning pages.
- **Cells.** One score pill, 0 to 100, green from 80, amber from 50. One good/bad pair, ✓ ✗. One control height. Every size and colour is a named value in one place.
- **Columns.** The score column is "Match" everywhere.
- **Answer form.** Table: #, Question, Match, Answer, Copy. The button reads "Find answers". The panel edits the answer (still never saved).
- **Match feedback.** Table with checkboxes; the panel shows one pair and its actions.
- **Jobs.** Checkboxes, with "set status", ✓, ✗ and "clear selection" for the selected rows; one request for all. Selection is kept across pages and cleared by a filter change.

## Not included

Saving answers to `answers.yaml`; a component library or build step.

## Calls made while building

- The job title selects the row, so the apply page has its own "apply ↗" link.
- On a small window the closed panel stays as a thin bar, so the overview can be opened.
