from __future__ import annotations

from pathlib import Path


def _env_example_vars() -> set[str]:
    names: set[str] = set()
    for raw in Path(".env.example").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        names.add(line.split("=", 1)[0])
    return names


def test_every_env_example_variable_is_wired_in_digest_workflow() -> None:
    workflow = Path(".github/workflows/digest.yml").read_text(encoding="utf-8")
    for name in _env_example_vars():
        assert f"{name}:" in workflow
    assert "JOB_DIGEST_PROFILE:" in workflow
