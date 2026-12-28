---
role: plan
status: open
created: 2026-12-28
last_updated: 2026-12-28
---

# Duplicate Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local command that lists what the duplicate rule merges and what it misses.

**Architecture:** Pure matching and formatting in a new module, one new read method on the storage port, and a read-only CLI command that joins them.

**Tech Stack:** Python 3.12, SQLAlchemy store, pytest.

**Spec:** [docs/superpowers/specs/2026-12-28-dupes-report-design.md](../specs/2026-12-28-dupes-report-design.md)

## Global Constraints

- [AGENTS.md](../../../AGENTS.md) applies: no live calls in tests, never read `private/`, `.env` or `profile.yaml`, mypy clean, comments say why.
- No new dependency, setting or schema change. No dialect-specific SQL.
- Read-only: opens the store with `migrate=False` and writes nothing.
- Refuses to run when `GITHUB_ACTIONS=true`, with exit code 2. Job content is printed, never logged.
- `processing/dedupe.py` does not change: what the digest sends stays the same.
- No git commits, pushes or branch changes: each task ends with the owner's review.

## Review Focus

1. A company made only of suffix words (`Limited`) must not match every other such company.
2. A title that cleans to nothing (`(Remote)`) is left out, not matched to other empty titles.
3. Many listings of one job print as one group and at most one pair per other group.
4. Line breaks or control characters in a company or title must not break the output lines.
5. An empty database prints zero counts and exits 0.

---

### Task 1: Matching and report

**Files:**
- Create: `src/job_digest/processing/dupes.py`
- Test: `tests/unit/processing/test_dupes.py`

**Interfaces:**
- Consumes: `normalize_title` from `processing/normalize.py`, `Job`, `make_job` from `tests/unit/processing/helpers.py`.
- Produces:
  - `Group = list[Job]`
  - `find_exact(jobs: Iterable[Job]) -> list[Group]`: groups of two or more.
  - `find_near(jobs: Iterable[Job]) -> list[tuple[Group, Group]]`: each side is a group of any size.
  - `format_dupes(jobs: Sequence[Job]) -> list[str]`

- [ ] **Step 1: Write the failing tests**

```python
def _job(i: str, company: str, title: str, source: str = "himalayas") -> Job:
    return make_job(
        source=source,
        source_job_id=i,
        company=company,
        company_normalized=normalize_company(company),
        title=title,
    )


def test_exact_groups_need_two_listings() -> None:
    jobs = [
        _job("1", "Acme", "Backend Engineer"),
        _job("2", "Acme", "Backend Engineer (Remote)", "wwr"),
        _job("3", "Acme", "Data Engineer"),
    ]
    assert [[j.source_job_id for j in g] for g in find_exact(jobs)] == [["1", "2"]]


@pytest.mark.parametrize("other", ["Acme Inc", "Acme Pvt Ltd", "Acme Labs"])
def test_company_variants_are_near(other: str) -> None:
    jobs = [_job("1", "Acme", "Backend Engineer"), _job("2", other, "Backend Engineer")]
    assert len(find_near(jobs)) == 1


@pytest.mark.parametrize(
    ("title", "near"),
    [
        ("Backend Engineer Senior Platform", True),  # 3 of 4 words
        ("Senior Backend Engineer Payments Team", True),  # 3 of 5, the limit
        ("Senior Data Engineer", False),  # 2 of 4
    ],
)
def test_title_share_limit(title: str, near: bool) -> None:
    jobs = [_job("1", "Acme", "Senior Backend Engineer"), _job("2", "Acme", title)]
    assert bool(find_near(jobs)) is near


@pytest.mark.parametrize(
    ("left", "right"),
    [("Acme", "Acmex"), ("Acme Labs", "Acme Studio"), ("Limited", "Co")],
)
def test_different_companies_are_not_near(left: str, right: str) -> None:
    jobs = [_job("1", left, "Backend Engineer"), _job("2", right, "Backend Engineer")]
    assert find_near(jobs) == []


def test_empty_company_or_title_is_left_out() -> None:
    jobs = [
        _job("1", "", "Backend Engineer"),
        _job("2", "", "Backend Engineer"),
        _job("3", "Acme", "(Remote)"),
        _job("4", "Acme", "(Remote)"),
    ]
    assert find_exact(jobs) == []
    assert find_near(jobs) == []


def test_many_copies_make_one_pair() -> None:
    jobs = [_job(str(i), "Acme", "Backend Engineer") for i in range(3)]
    jobs.append(_job("9", "Acme Inc", "Backend Engineer"))
    assert len(find_near(jobs)) == 1


def test_report_labels_and_orders_cross_source_first() -> None:
    jobs = [
        _job("1", "Aaa", "Backend Engineer"),
        _job("2", "Aaa", "Backend Engineer"),
        _job("3", "Zzz", "Backend\nEngineer"),
        _job("4", "Zzz", "Backend Engineer", "wwr"),
    ]
    lines = format_dupes(jobs)
    heads = [line for line in lines if line.endswith("-source")]
    assert [h.split()[-1] for h in heads] == ["cross-source", "same-source"]
    assert all("\n" not in line for line in lines)
    assert lines[-1] == "4 listings, 2 exact groups, 0 near pairs"


def test_report_on_no_jobs() -> None:
    assert format_dupes([])[-1] == "0 listings, 0 exact groups, 0 near pairs"
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/processing/test_dupes.py -q`. Expected: FAIL, module not found.

- [ ] **Step 3: Implement the three functions**

- Exact key: `(job.company_normalized, normalize_title(job.title))`; skip if either is empty. This mirrors `dedupe._key`.
- Company core: drop trailing words in `LEGAL_SUFFIXES` = `inc incorporated llc ltd limited gmbh corp corporation co pvt private plc pte ag ab sa sas srl bv oy`. An empty core matches only by exact key.
- Variant: cores equal, or the shorter core's words are the leading words of the longer.
- Title near: `5 * shared >= 3 * distinct` on the word sets of the cleaned titles.
- Compare only groups whose cores share a first word, so a large database stays fast.
- Order: cross-source before same-source, then company, then title.
- Output: an `Exact matches` section, a `Near matches` section, then the count line. Each entry starts with a line ending in `cross-source` or `same-source`; each listing line holds company, title, source, regions (`anywhere` if empty), posted date (`YYYY-MM-DD`) and `source_url`, with runs of whitespace collapsed and unprintable characters removed.

- [ ] **Step 4: Run** the same command. Expected: PASS.

- [ ] **Step 5: Owner review.**

---

### Task 2: Storage method, command and docs

**Files:**
- Modify: `src/job_digest/storage/base.py`, `src/job_digest/storage/sqlalchemy_store.py`, `src/job_digest/cli.py`
- Modify: `docs/SPEC.md` (§12), `docs/PLAN.md`
- Test: `tests/integration/storage_contract.py`, `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `format_dupes(jobs: Sequence[Job]) -> list[str]` from Task 1.
- Produces: `Storage.get_jobs_posted_since(since: datetime) -> list[Job]`; command `job-digest dupes [--days N]`.

- [ ] **Step 1: Write the failing tests**

In `storage_contract.py`, following its existing test style: upsert a job posted before `since`, one exactly at it and one after; `get_jobs_posted_since(since)` returns the last two, with no profile link needed.

In `test_cli.py`, following the `queries` tests:

- `test_dupes_refuses_in_github_actions`: exit 2, stderr has `dupes refuses to run in GitHub Actions`.
- `test_dupes_rejects_days_below_one`: `["dupes", "--days", "0"]` exits 1, stderr has `--days must be at least 1`.
- `test_dupes_reports_stored_copies`: on an empty schema prints `0 listings` and exits 0; after storing the same company and title from `himalayas` and `wwr` posted now, plus one copy posted 40 days ago, prints `2 listings, 1 exact groups, 0 near pairs`; with `--days 60` prints `3 listings`.

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_cli.py tests/integration/test_sqlite.py -q`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

- `get_jobs_posted_since`: select `JobTable` where `posted_at >= since`, mapped with `_row_to_job`.
- `_cmd_dupes(args, env)` in `cli.py`, shaped like `_cmd_funnel`. `--days` defaults to `settings.max_age_days`. No profile is loaded.
- SPEC §12, after the `queries` row: ``| `job-digest dupes [--days N]` | Over stored jobs posted in the last N days (default: the maximum job age), lists groups the duplicate rule treats as one job, then pairs it keeps apart that have the same or a variant company name and share at least 60% of title words. Each is marked cross-source or same-source. Changes nothing. Local only — refuses to run inside GitHub Actions |`` A variant is equal after legal suffixes are removed, or one name being the leading words of the other; say so in the row.
- PLAN: delete the bullet about the `dupes` report.
- Set `last_updated` on each changed document to the day of the change.

- [ ] **Step 4: Run** `uv run pytest -q`, `uv run mypy src`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run python scripts/check_docs.py`. Expected: all pass.

- [ ] **Step 5: Owner review.** The owner runs `uv run job-digest dupes` against the real database and judges the pairs. Postgres tests: `make test`.
