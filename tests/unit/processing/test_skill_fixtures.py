from __future__ import annotations

from pathlib import Path

import yaml

from job_digest.config.profile import Skill
from job_digest.processing.scoring import skill_matches_text
from tests.unit.processing.helpers import make_job


def _cases(name: str) -> list[dict[str, object]]:
    path = Path("tests/fixtures/skills") / name
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def test_skill_false_positives_do_not_match() -> None:
    for case in _cases("false_positives.yaml"):
        skill = Skill(
            name=str(case["skill"]),
            weight=1,
            aliases=list(case.get("aliases") or []),
            case_sensitive=bool(case.get("case_sensitive", False)),
            require_near=case.get("require_near"),  # type: ignore[arg-type]
            scope=case.get("scope"),  # type: ignore[arg-type]
        )
        job = make_job(
            title="Backend Engineer",
            title_normalized="backend engineer",
            tags=[],
            description=str(case["text"]),
        )
        assert not skill_matches_text(skill, job), case["text"]


def test_skill_true_positives_match() -> None:
    for case in _cases("true_positives.yaml"):
        skill = Skill(
            name=str(case["skill"]),
            weight=1,
            aliases=list(case.get("aliases") or []),
            case_sensitive=bool(case.get("case_sensitive", False)),
            require_near=case.get("require_near"),  # type: ignore[arg-type]
            scope=case.get("scope"),  # type: ignore[arg-type]
        )
        field = str(case.get("field") or "description")
        if field == "title":
            job = make_job(
                title=str(case["text"]),
                title_normalized=str(case["text"]).lower(),
                tags=[],
                description="",
            )
        else:
            job = make_job(
                title="Backend Engineer",
                title_normalized="backend engineer",
                tags=[],
                description=str(case["text"]),
            )
        assert skill_matches_text(skill, job), case["text"]
