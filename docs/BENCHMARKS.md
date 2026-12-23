---
role: truth
created: 2026-12-23
last_updated: 2026-12-23
note: Living log. Add a row each time you measure; never edit an old row.
---

# Benchmarks

Database size over time, so growth can be compared and the retention question (SPEC §10.3) answered with data.

**How to measure:** run the query in [HOWTO.md](HOWTO.md) ("Check the database size") in the Neon SQL editor. It prints table names, row estimates and sizes only. Add one row per table to the log below, and one line to the growth summary.

## Size log

| Date | Runs so far | Sources | `jobs` | `job_evaluations` | `profile_job_matches` | `sent_history` | `runs` |
|---|---|---|---|---|---|---|---|
| 2026-12-23 | 16 | Himalayas, WWR | 3,251 rows, 15 MB | 7,047 rows, 1,848 kB | 5,530 rows, 1,616 kB | 136 rows, 56 kB | 16 rows, 32 kB |

## Growth summary

| Date | Per job | Per daily run | Free 0.5 GB lasts about |
|---|---|---|---|
| 2026-12-23 | 4.6 KB, mostly descriptions | about 1 MB | 16 months |
