---
role: plan
status: done
created: 2026-12-29
last_updated: 2026-12-29
---

# Full-height layout, sorting and pages

## Why

The sent-jobs table grows every day, and the page wastes height and cuts columns off.

## Approaches

| Approach | Trade-off |
|---|---|
| Sort and page in the browser (picked) | Small change; filters and overview still cover every job; all rows are loaded |
| Sort and page in the database | Scales further; filters, sort and overview move to the server |

## Design

As the approved mockup.

- The page fills the window. The table, the panel and the cards each scroll inside it, and table headers stay in view. A very short window scrolls the page instead.
- Jobs are ordered by sent date, then score, both descending. A header re-sorts; a job with no score counts as lowest.
- 50 rows a page. A filter or sort change returns to the first page. The overview counts every page.
- A narrow table folds Profile and Applied into the job cell; a very narrow one shows each row as a card.
- On a small window the menu is on top and the panel is a sheet from the bottom, closed until a job is selected. That does not change what the browser remembers for a large window.
