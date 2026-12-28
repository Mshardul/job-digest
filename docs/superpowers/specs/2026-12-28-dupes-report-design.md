---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-29
---

# Duplicate report — design

## Why

Four sources now feed the digest, so one job is more likely to arrive twice. Before changing how copies are matched, the owner wants to see what the current rule merges wrongly and what it misses.

## Goals

- List the stored listings the current rule treats as one job.
- List likely copies the current rule keeps apart.
- Give enough on each line to judge a pair by eye.

Not goals: changing which jobs are sent, merging copies, `also_on`, comparing descriptions, and marking pairs true or false.

## Constraints

Local, and read-only on the database: it writes only the list file, runs no migration and refuses to run inside GitHub Actions. No new dependency, setting or schema change. Database code stays portable.

## Approaches

How wide the near-match search is:

- Titles only, same company: fewest false pairs, but blind to company spelled differently.
- **Titles and company names (chosen):** also sees `Acme Inc` against `Acme`, with some false pairs.
- Descriptions too: would see renamed titles, but noisier. Can be added if the report shows such misses.

## Design

`job-digest dupes [--days N]` covers stored jobs posted in the last N days (default: the maximum job age, 30). Jobs with no company or title are left out, as they never match.

**Exact matches.** Groups of two or more listings with the same company and title under the current rule. These show wrong merges, such as one title hired in two countries.

**Near matches.** Pairs of groups that the rule keeps apart, where both hold:

- The company is the same, or a variant: equal once legal suffixes (`Inc`, `LLC`, `Ltd`, `Limited`, `GmbH`, `Corp`, `Co`, `Pvt`, `Private` and the like) are removed, or one name is the leading words of the other (`Acme`, `Acme Labs`).
- The titles share at least 60% of their words (shared words over all distinct words), after the existing title cleaning.

The terminal shows only a summary: counts by cross-source and same-source, how many exact groups share a region, and the most repeated companies. The full list is written to `review/dupes.txt`, replaced on each run and gitignored.

In that file, each listing line shows company, title, source, regions, posted date and listing URL. Every group or pair is labelled cross-source or same-source, and cross-source ones come first. The output ends with the number of listings read, exact groups and near pairs.

Company cleaning and the suffix list apply to the report only; matching in the digest is unchanged.

The command reads through the storage port, which gains one method returning jobs posted since a given time, for all profiles.

[SPEC §12](../../SPEC.md) gains the command, and [PLAN](../../PLAN.md) drops the item, in the same change as the code.

## Left to the builder

Output layout and module placement.
