from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest
import yaml

from job_digest.cli import main
from job_digest.config.profile import PROFILE_ENV_VAR


def _valid_file() -> dict[str, Any]:
    return {
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Germany", "EU", "Worldwide"],
        "min_fit": 45,
        "scoring": {"skills_fit": 40},
        "profiles": [
            {
                "id": "backend-lead",
                "name": "Backend Lead",
                "profile_version": 1,
                "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                "skills": [{"name": "Python", "weight": 10}],
            }
        ],
    }


def test_validate_profile_success(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv(PROFILE_ENV_VAR, yaml.safe_dump(_valid_file()))
    code = main(["validate-profile"])
    captured = capsys.readouterr()
    assert code == 0
    assert "Profile is valid." in captured.out
    assert captured.err == ""


def test_validate_profile_failure_is_specific_and_nonzero(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    data = deepcopy(_valid_file())
    data.pop("user_id")
    monkeypatch.setenv(PROFILE_ENV_VAR, yaml.safe_dump(data))
    code = main(["validate-profile"])
    captured = capsys.readouterr()
    assert code == 1
    assert "user_id" in captured.err
    assert "Error:" in captured.err
    # must not echo profile values beyond field names
    assert "me" not in captured.out
    assert "me" not in captured.err


def test_validate_profile_warns_for_low_min_fit(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    data = deepcopy(_valid_file())
    data["min_fit"] = data["scoring"]["skills_fit"]
    monkeypatch.setenv(PROFILE_ENV_VAR, yaml.safe_dump(data))
    code = main(["validate-profile"])
    captured = capsys.readouterr()
    assert code == 0
    assert "Profile is valid." in captured.out
    assert "Warning:" in captured.err
    assert "skills alone could qualify" in captured.err
    assert "backend-lead" in captured.err


def test_validate_profile_hides_ids_in_github_actions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = deepcopy(_valid_file())
    data["min_fit"] = data["scoring"]["skills_fit"]
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv(PROFILE_ENV_VAR, yaml.safe_dump(data))
    code = main(["validate-profile"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert code == 0
    assert "backend-lead" not in combined
    assert "Backend Lead" not in combined
