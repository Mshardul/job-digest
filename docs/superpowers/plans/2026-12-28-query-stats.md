---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Per-query Himalayas Stats Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show which Himalayas queries never bring a good job, and count each new job once.

**Architecture:** `HimalayasSource` fills per-query numbers on `SourceStats`; the pipeline saves them in the run's `source_stats` JSON. A new read-only command joins them with stored evaluations.

**Tech Stack:** Python 3.12+, pydantic, SQLAlchemy store, pytest with fake sources and `httpx.MockTransport`.

**Spec:** [docs/superpowers/specs/2026-12-28-query-stats-design.md](../specs/2026-12-28-query-stats-design.md)

## Global Constraints

- No schema change, no new storage method, no new dependency, no live API calls in tests.
- Logs carry counts only; never a query string.
- The command refuses to run inside GitHub Actions.
- SPEC changes land with the code they describe.
- No git commits, pushes or branch changes: each task ends with the owner's review.

## Review Focus

1. Stored runs with no per-query data: skipped, and a clear message if none has any.
2. A query that failed partway: marked failed, its requests still counted.
3. A job found by two queries: counts as "only here" for neither.
4. No stored profile evaluation for a job: it is not "good".

---

### Task 1: Count each new job once

**Files:**
- Modify: `src/job_digest/pipeline.py` (`store_page` and the funnel in the run function)
- Test: `tests/unit/test_pipeline.py`

- [ ] **Step 1: Write the failing test.** A `FakeSource` whose `fetch_with_stats` calls `on_page` twice with the same two jobs, on an empty store:

```python
def test_new_counts_a_repeated_job_once(...) -> None:
    assert summary.funnel["fetched"] == 2
    assert summary.funnel["new"] == 2
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_pipeline.py -k repeated -v`. Expected: FAIL, `new` is 4.
- [ ] **Step 3: Implement.** Replace the `stored_count - known_before` arithmetic for `new` with a set of `(source, source_job_id)`: add each page job not in `known_at_start`, then remove the store failures. The "stored jobs" log line keeps its counts.
- [ ] **Step 4: Run** `uv run pytest tests/unit/test_pipeline.py`. Expected: PASS. Owner review.

### Task 2: Save per-query stats

**Files:**
- Modify: `src/job_digest/sources/himalayas.py`, `src/job_digest/pipeline.py`, `docs/SPEC.md` (§10.5)
- Test: `tests/unit/sources/test_himalayas.py`, `tests/unit/test_pipeline.py`

**Interfaces:**
- Produces: `QueryStats(requests: int = 0, job_ids: list[str], failed: bool = False)` dataclass and `SourceStats.queries: dict[str, QueryStats]` (default empty), in `himalayas.py`.
- Produces, in `run.source_stats["himalayas"]["queries"]`: `{query: {"requests": int, "returned": int, "only": [source_job_id, ...], "failed": bool}}`.

- [ ] **Step 1: Write the failing source test.** Two queries whose pages share one job, a third answering HTTP 500:

```python
def test_records_per_query_stats() -> None:
    assert stats.queries["a"].job_ids == ["shared", "only-a"]
    assert stats.queries["a"].requests == 1
    assert stats.queries["c"].failed is True
    assert stats.queries["c"].requests >= 1
```

- [ ] **Step 2: Write the failing pipeline test:** a fake source returns `SourceStats(queries=...)` for queries `a` (`x`, `y`) and `b` (`x`):

```python
    saved = run.source_stats["himalayas"]["queries"]
    assert saved["a"] == {"requests": 1, "returned": 2, "only": ["y"], "failed": False}
    assert saved["b"]["only"] == []
```

- [ ] **Step 3: Run** `uv run pytest tests/unit/sources/test_himalayas.py tests/unit/test_pipeline.py -v`. Expected: the new tests FAIL.
- [ ] **Step 4: Implement.** In `run_query`, take the client's `request_count` before and after. Jobs of a failed query are those its pages delivered before the error. In the pipeline, merge `stats.queries` into `combined`, and compute `only` when saving. Sources without queries save an empty object.
- [ ] **Step 5: SPEC §10.5:** add per-query Himalayas numbers to the per-run line; query strings are stored in the database and never logged.
- [ ] **Step 6: Run** `uv run pytest`. Expected: PASS. Owner review.

### Task 3: `queries` command

**Files:**
- Modify: `src/job_digest/report.py`, `src/job_digest/cli.py`, `docs/SPEC.md` (§12), `docs/PLAN.md`
- Test: `tests/unit/test_report.py`, `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: the saved shape from Task 2; `job_ids_by_source_ids("himalayas", ids)`; `get_evaluations(user_id, profile_id, job_ids)`; `Profile.min_fit`.
- Produces: `format_queries(runs: Iterable[RunRecord], good_ids: set[str]) -> list[str]` in `report.py`; command `job-digest queries [--runs N]`, default 7.

- [ ] **Step 1: Write the failing report tests**

```python
def test_queries_sum_runs_and_list_removal_candidates_first() -> None:
    lines = format_queries([run_1, run_2], good_ids={"y"})
    assert lines[1].split() == ["2", "2", "0", "0", "b"]
    assert lines[2].split() == ["2", "4", "1", "1", "a"]


def test_queries_without_data() -> None:
    assert format_queries([run_without_queries], set()) == []
```

Columns: `requests returned only good query`; the first line is that header. Sort by `good`, then `only`, then query. `only` and `good` count distinct job ids across runs. A query in fewer runs than the others ends with `(N runs)`; a query that ever failed ends with `(failed M)`. Add a test for each suffix.

- [ ] **Step 2: Write the failing CLI tests:** with `GITHUB_ACTIONS=true`, `main(["queries"])` returns 2 and prints `queries refuses to run in GitHub Actions`; with a seeded store where one "only" job has an evaluation with `status="eligible_not_sent"` and `fit` at `min_fit`, and another below it, the `good` column is 1; an empty store prints `no per-query stats stored`.
- [ ] **Step 3: Run** `uv run pytest tests/unit/test_report.py tests/unit/test_cli.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement** `_cmd_queries` like `_cmd_funnel`, loading profiles for `min_fit`. Good means status `sent` or `eligible_not_sent` and `fit >= min_fit` for any profile.
- [ ] **Step 5: Docs.** SPEC §12 row for the command. PLAN: "Cut Himalayas queries that bring no good job, after a week of per-query stats" and "Richer run records and logs, as needs come up".
- [ ] **Step 6: Run** `uv run ruff format --check . && uv run ruff check . && uv run mypy src && uv run pytest && python3 scripts/check_docs.py`. Expected: all pass. Owner review.

### Task 4: Location gaps

**Files:** `src/job_digest/processing/normalize.py` (`location_regions`), `docs/SPEC.md` (§4.5), `tests/unit/processing/test_normalize.py`

- [ ] Failing test: `"Anywhere in the World"` and `"Anywhere, USA"` give `[]`; `"India (Remote)"` gives `["India"]`; `"Remote, USA"` stays `["United States"]`.
- [ ] Implement, update SPEC, run the file's tests.

### Task 5: Paging after another source fails

**Files:** `src/job_digest/cli.py` (`_previous_fetch_incomplete`), `docs/SPEC.md` (§4.2), `tests/unit/test_cli_run.py`

- [ ] Failing test: a last fetch with `fetch_complete` 0 and no Himalayas failed query is not incomplete; with a Himalayas failed query it is; with no source stats it is.
- [ ] Implement, update SPEC, run every check.
