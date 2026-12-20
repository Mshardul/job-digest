from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
import yaml

from job_digest.config.profile import PROFILE_ENV_VAR, load_profiles, validate_profile


def _valid_file() -> dict[str, Any]:
    return {
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Germany", "EU", "Worldwide"],
        "primary_languages": ["Python", "Go"],
        "exclude": {
            "roles": ["Frontend"],
            "levels": ["Intern"],
            "title_languages": ["PHP"],
        },
        "min_fit": 45,
        "scoring": {
            "role_fit": 40,
            "skills_fit": 40,
            "region_known": 10,
            "pay_listed": 10,
            "language_penalty": 20,
        },
        "profiles": [
            {
                "id": "backend-lead",
                "name": "Backend Lead",
                "profile_version": 1,
                "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
                "skills": [{"name": "Python", "weight": 10}],
            },
            {
                "id": "platform",
                "name": "Platform",
                "profile_version": 2,
                "enabled": False,
                "role_tiers": [{"points": 30, "titles": ["Senior Software Engineer"]}],
                "skills": [{"name": "Kotlin", "weight": 8}],
                "skills_saturation": 12,
                "exclude": {"roles": ["Manager"]},
                "min_fit": 50,
                "scoring": {"skills_fit": 35},
            },
        ],
    }


def _set_profile(monkeypatch: pytest.MonkeyPatch, data: dict[str, Any]) -> None:
    monkeypatch.setenv(PROFILE_ENV_VAR, yaml.safe_dump(data))


def test_merges_shared_fields_into_each_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_profile(monkeypatch, _valid_file())
    profiles = load_profiles()
    assert [profile.id for profile in profiles] == ["backend-lead", "platform"]
    first, second = profiles
    assert first.user_id == "me"
    assert first.timezone == "Europe/Berlin"
    assert first.eligible_regions == ["Germany", "EU", "Worldwide"]
    assert first.primary_languages == ["Python", "Go"]
    assert first.name == "Backend Lead"
    assert first.enabled is True
    assert first.min_fit == 45
    assert first.profile_version == 1
    assert second.name == "Platform"
    assert second.enabled is False
    assert second.user_id == "me"
    assert second.timezone == "Europe/Berlin"


def test_exclude_lists_are_unioned_without_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _valid_file()
    data["profiles"][1]["exclude"] = {"roles": ["Frontend", "Manager"]}
    _set_profile(monkeypatch, data)
    profiles = load_profiles()
    assert profiles[0].exclude.roles == ["Frontend"]
    assert profiles[1].exclude.roles == ["Frontend", "Manager"]
    assert profiles[1].exclude.levels == ["Intern"]
    assert profiles[1].exclude.title_languages == ["PHP"]


def test_profile_overrides_min_fit_scoring_and_saturation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_profile(monkeypatch, _valid_file())
    first, second = load_profiles()
    assert first.min_fit == 45
    assert first.scoring.skills_fit == 40
    assert first.skills_saturation == 5.0
    assert second.min_fit == 50
    assert second.scoring.skills_fit == 35
    assert second.scoring.role_fit == 40
    assert second.skills_saturation == 12


def test_shared_exclude_not_mutated_between_profiles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_profile(monkeypatch, _valid_file())
    first, second = load_profiles()
    assert "Manager" in second.exclude.roles
    assert "Manager" not in first.exclude.roles
    first.exclude.roles.append("Director")
    assert "Director" not in second.exclude.roles


def test_duplicate_ids_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _valid_file()
    data["profiles"][1]["id"] = "backend-lead"
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any("backend-lead" in err for err in errors)

    data = _valid_file()
    data["profiles"][0]["id"] = "Backend-Lead"
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any("id" in err for err in errors)


def test_missing_min_fit_everywhere_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _valid_file()
    data.pop("min_fit")
    data["profiles"][1].pop("min_fit")
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any("min_fit" in err and "backend-lead" in err for err in errors)


def test_empty_profiles_list_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _valid_file()
    data["profiles"] = []
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any("profiles" in err for err in errors)


def test_flat_legacy_file_gets_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    data = {
        "profile_version": 1,
        "user_id": "me",
        "timezone": "Europe/Berlin",
        "eligible_regions": ["Germany"],
        "role_tiers": [{"points": 40, "titles": ["Tech Lead"]}],
        "min_fit": 45,
    }
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any("profiles" in err for err in errors)


def test_per_profile_profile_version_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _valid_file()
    data["profiles"][0].pop("profile_version")
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any("profile_version" in err for err in errors)


def test_no_enabled_profile_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _valid_file()
    data["profiles"][0]["enabled"] = False
    _set_profile(monkeypatch, data)
    errors, warnings = validate_profile()
    assert errors == []
    assert any("enabled" in warning for warning in warnings)


def test_loads_from_env_string(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _valid_file()
    _set_profile(monkeypatch, data)
    profiles = load_profiles()
    assert profiles[0].user_id == data["user_id"]
    assert profiles[0].profile_version == data["profiles"][0]["profile_version"]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d.pop("user_id"), "user_id"),
        (lambda d: d["profiles"][0].pop("profile_version"), "profile_version"),
        (lambda d: d["profiles"][0].update({"profile_version": 0}), "profile_version"),
        (lambda d: d["profiles"][0].update({"role_tiers": []}), "role_tiers"),
        (lambda d: d.update({"eligible_regions": []}), "eligible_regions"),
        (lambda d: d.update({"timezone": ""}), "timezone"),
        (lambda d: d.update({"min_fit": -1}), "min_fit"),
        (lambda d: d.update({"extra_field": 1}), "extra_field"),
    ],
)
def test_invalid_profiles_report_specific_error(
    monkeypatch: pytest.MonkeyPatch,
    mutate: Any,
    expected: str,
) -> None:
    data = deepcopy(_valid_file())
    mutate(data)
    _set_profile(monkeypatch, data)
    errors, _ = validate_profile()
    assert errors
    assert any(expected in err for err in errors)


def test_invalid_yaml_reports_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PROFILE_ENV_VAR, ": [unterminated")
    errors, _ = validate_profile()
    assert errors
    assert any("not valid YAML" in err for err in errors)


def test_empty_profile_reports_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PROFILE_ENV_VAR, "")
    errors, _ = validate_profile()
    assert errors
    assert any("empty" in err.lower() for err in errors)


def test_min_fit_at_or_below_skills_fit_warns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = deepcopy(_valid_file())
    data["min_fit"] = data["scoring"]["skills_fit"]
    data["profiles"][1]["min_fit"] = 50
    _set_profile(monkeypatch, data)
    errors, warnings = validate_profile()
    assert errors == []
    assert any(
        "backend-lead" in w and "skills alone could qualify" in w for w in warnings
    )
    assert any("§6.1" in w or "6.1" in w for w in warnings)


def test_invalid_timezone_fails_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    data = deepcopy(_valid_file())
    data["timezone"] = "Not/AZone"
    _set_profile(monkeypatch, data)
    errors, _warnings = validate_profile()
    assert errors
    assert any(
        "timezone" in error.lower() or "zone" in error.lower() for error in errors
    )


def test_example_profile_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    data = yaml.safe_load(Path("profile.example.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    _set_profile(monkeypatch, data)
    errors, warnings = validate_profile()
    assert errors == []
    assert warnings == []
    profiles = load_profiles()
    assert len(profiles) == 2
    assert profiles[0].id != profiles[1].id
