from __future__ import annotations

from datetime import UTC, datetime

from job_digest.report import (
    format_explain,
    format_funnel,
    format_job_header,
    format_queries,
)
from job_digest.storage.base import JobEvaluation, RunRecord
from tests.unit.processing.helpers import make_job

WHEN = datetime(2026, 12, 22, 2, 15, tzinfo=UTC)


def _evaluation(**overrides: object) -> JobEvaluation:
    data: dict[str, object] = {
        "user_id": "me",
        "profile_id": "backend-lead",
        "job_id": 1,
        "status": "sent",
        "fit": 60,
        "score": 80,
        "score_breakdown": {
            "role_points": 30,
            "matched_tier": 30,
            "skills": [{"name": "Python", "location": "title_tags", "factor": 1.0}],
            "skills_fit": 30,
            "region_known": 10,
            "pay_listed": 10,
            "completeness": 20,
            "language_penalty": 0,
            "fit": 60,
            "total": 80,
        },
        "matched_skills": [],
        "exclusion_reason": None,
        "region_source": "structured",
        "profile_version": 2,
        "evaluated_at": WHEN,
    }
    data.update(overrides)
    return JobEvaluation.model_validate(data)


def test_explain_shows_every_part_of_the_score() -> None:
    text = "\n".join(format_explain(make_job(), "backend-lead", _evaluation()))
    assert "[backend-lead]" in text
    assert "status sent" in text
    assert "Python: title_tags x1.0" in text
    assert "= fit" in text and "60" in text
    assert "= total" in text and "80" in text
    assert "profile v2" in text


def test_explain_excluded_job_shows_reason_and_no_breakdown() -> None:
    evaluation = _evaluation(
        status="excluded",
        exclusion_reason="role",
        fit=0,
        score=0,
        score_breakdown={},
    )
    text = "\n".join(format_explain(make_job(), "p", evaluation))
    assert "excluded (role)" in text
    assert "excluded before scoring" in text


def test_explain_handles_missing_evaluation() -> None:
    text = "\n".join(format_explain(make_job(), "p", None))
    assert "not evaluated" in text


def test_explain_reads_breakdown_stored_before_completeness() -> None:
    old = _evaluation(
        score_breakdown={
            "role_points": 30,
            "matched_tier": 30,
            "skills": [],
            "skills_fit": 0,
            "completeness": 0,
            "language_penalty": 0,
            "fit": 30,
            "total": 30,
        }
    )
    assert "= total" in "\n".join(format_explain(make_job(), "p", old))


def test_job_header_names_title_company_and_url() -> None:
    text = "\n".join(format_job_header(make_job()))
    assert "Senior Backend Engineer at Northwind Labs" in text
    assert "https://example.test/apply/1" in text


def _run(**funnel: object) -> RunRecord:
    return RunRecord(
        id=7,
        started_at=WHEN,
        ended_at=WHEN,
        outcome="ok",
        source_stats={
            "himalayas": {"jobs": 40, "requests": 9, "failed_queries": 1},
        },
        funnel=dict(funnel),
        status_counts={},
    )


def test_funnel_lists_counts_and_gates_by_size() -> None:
    run = _run(
        fetched=40,
        new=12,
        excluded=30,
        scored=10,
        below_min_fit=6,
        selected=4,
        sent=4,
        did_fetch=1,
        fetch_complete=1,
        excluded_by_gate={"role": 20, "region": 10},
    )
    text = "\n".join(format_funnel([run]))
    assert "run 7" in text
    assert "fetched 40" in text and "sent 4" in text
    assert text.index("role 20") < text.index("region 10")
    assert "himalayas: 40 jobs, 9 requests, 1 failed queries" in text


def test_funnel_marks_incomplete_fetch_and_missing_funnel() -> None:
    incomplete = "\n".join(format_funnel([_run(did_fetch=1, fetch_complete=0)]))
    assert "(incomplete)" in incomplete
    empty = "\n".join(format_funnel([_run()]))
    assert "no funnel recorded" in empty


def _query_run(queries: dict[str, object] | None) -> RunRecord:
    stats = {"himalayas": {"queries": queries}} if queries is not None else {}
    return RunRecord(
        started_at=WHEN,
        outcome="ok",
        source_stats=stats,
        funnel={},
        status_counts={},
    )


def _query(ids: list[str], failed: bool = False) -> dict:
    return {"requests": 1, "ids": ids, "failed": failed}


def _rows(lines: list[str]) -> dict[str, list[str]]:
    return {line.split()[5]: line.split()[:5] for line in lines[1:]}


def test_queries_sum_runs_and_list_removal_candidates_first() -> None:
    run = _query_run({"a": _query(["x", "y"]), "b": _query(["x"])})
    lines = format_queries(
        [run, run], good={"p": {"y"}}, owners={"a": {"p"}, "b": {"p"}}
    )
    assert lines[0].split() == [
        "requests",
        "returned",
        "only",
        "good",
        "drop",
        "query",
    ]
    assert lines[1].split() == ["2", "2", "0", "0", "yes", "b"]
    assert lines[2].split() == ["2", "4", "1", "1", "-", "a"]


def test_queries_sharing_a_good_job_are_not_both_dropped() -> None:
    run = _query_run({"a": _query(["x"]), "b": _query(["x"])})
    rows = _rows(
        format_queries([run], good={"p": {"x"}}, owners={"a": {"p"}, "b": {"p"}})
    )
    assert sorted(row[4] for row in rows.values()) == ["-", "yes"]


def test_queries_of_another_profile_do_not_cover_a_job() -> None:
    run = _query_run({"a": _query(["x"]), "b": _query(["x"])})
    rows = _rows(
        format_queries(
            [run], good={"p": {"x"}, "q": {"x"}}, owners={"a": {"p"}, "b": {"q"}}
        )
    )
    assert [rows["a"][4], rows["b"][4]] == ["-", "-"]


def test_queries_mark_nothing_droppable_without_good_jobs() -> None:
    run = _query_run({"a": _query(["x"])})
    rows = _rows(format_queries([run], good={}, owners={"a": {"p"}}))
    assert rows["a"][4] == "-"


def test_queries_mark_missing_runs_and_failures() -> None:
    runs = [
        _query_run({"a": _query([], failed=True)}),
        _query_run({"a": _query([]), "b": _query([])}),
    ]
    lines = format_queries(runs, good={}, owners={"a": {"p"}, "b": {"p"}})
    assert lines[1].endswith("a  (failed 1)")
    assert lines[2].endswith("b  (1 runs)")


def test_queries_that_always_failed_are_not_dropped() -> None:
    run = _query_run({"a": _query([], failed=True), "b": _query(["x"])})
    rows = _rows(
        format_queries([run], good={"p": {"x"}}, owners={"a": {"p"}, "b": {"p"}})
    )
    assert [rows["a"][4], rows["b"][4]] == ["-", "-"]


def test_queries_no_profile_searches_are_left_out() -> None:
    run = _query_run({"a": _query(["x"]), "old": _query(["x"])})
    lines = format_queries([run], good={"p": {"x"}}, owners={"a": {"p"}})
    assert _rows(lines) == {"a": ["1", "1", "1", "1", "-"]}


def test_queries_without_data() -> None:
    assert format_queries([_query_run(None)], good={}, owners={}) == []
