from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from job_digest.wingman.fill.report import FieldResult, FillReport, write_report


def test_write_report_name_and_fields(tmp_path: Path) -> None:
    fields = [
        FieldResult(
            label="Notice period",
            required=True,
            outcome="match",
            entry_id="notice-period",
            score=1.0,
            planned_answer="30 days.",
        ),
        FieldResult(
            label="Hobbies",
            required=False,
            outcome="no_match",
            entry_id=None,
            score=0.0,
            planned_answer=None,
        ),
    ]
    path = write_report(tmp_path / "reports", "job-123", fields)
    assert path == tmp_path / "reports" / "job-123.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["job_id"] == "job-123"
    assert len(data["fields"]) == 2
    assert data["fields"][0]["label"] == "Notice period"
    assert data["fields"][0]["required"] is True
    assert data["fields"][0]["outcome"] == "match"
    assert data["fields"][0]["entry_id"] == "notice-period"
    assert data["fields"][0]["score"] == 1.0
    assert data["fields"][0]["planned_answer"] == "30 days."
    assert "title" not in FillReport.model_fields
    assert "company" not in FillReport.model_fields


@pytest.mark.parametrize("bad_id", ["", "../escape", "a/b", "/abs", "has space"])
def test_unsafe_job_id_is_refused(tmp_path: Path, bad_id: str) -> None:
    with pytest.raises(ValueError):
        write_report(tmp_path / "reports", bad_id, [])


def test_rewriting_same_job_replaces_file(tmp_path: Path) -> None:
    directory = tmp_path / "reports"
    first = [
        FieldResult(
            label="First",
            required=True,
            outcome="match",
            entry_id="a",
            score=1.0,
            planned_answer="one",
        )
    ]
    second = [
        FieldResult(
            label="Second",
            required=False,
            outcome="unsure",
            entry_id="b",
            score=0.6,
            planned_answer=None,
        )
    ]
    write_report(directory, "job-1", first)
    path = write_report(directory, "job-1", second)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert [field["label"] for field in data["fields"]] == ["Second"]
