from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_docs.py"
TODAY = date(2026, 12, 23)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_docs", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _doc(role: str = "truth", extra: str = "", updated: str = "2026-12-23") -> str:
    return (
        f"---\nrole: {role}\ncreated: 2026-11-16\nlast_updated: {updated}\n"
        f"{extra}---\n\n# Title\n"
    )


def test_checked_paths() -> None:
    is_checked = _load().is_checked
    assert is_checked("README.md")
    assert is_checked("docs/SPEC.md")
    assert not is_checked("docs/superpowers/plans/x.md")
    assert not is_checked("AGENTS.md")
    assert not is_checked("CLAUDE.md")


def test_valid_truth_and_plan_pass() -> None:
    check = _load().check_metadata
    assert check(_doc(), False, TODAY) == []
    assert check(_doc("plan", "status: open\n"), False, TODAY) == []


def test_missing_or_open_block_fails() -> None:
    check = _load().check_metadata
    assert check("# Title\n", False, TODAY)
    assert check("---\nrole: truth\n# Title\n", False, TODAY)


def test_field_rules() -> None:
    check = _load().check_metadata
    assert check(_doc("guide"), False, TODAY)
    assert check(_doc(updated="23-12-2026"), False, TODAY)
    assert check(_doc(updated="2026-01-01"), False, TODAY)
    assert check(_doc("plan"), False, TODAY)
    assert check(_doc("plan", "status: finished\n"), False, TODAY)
    assert check(_doc("truth", "status: open\n"), False, TODAY)
    assert check(_doc(extra="audience: internal\n"), False, TODAY)


def test_changed_file_needs_todays_date() -> None:
    check = _load().check_metadata
    assert check(_doc(updated="2026-12-22"), True, TODAY)
    assert check(_doc(updated="2026-12-22"), False, TODAY) == []
    assert check(_doc(), True, TODAY) == []


def _decisions(decision: str, reason: str) -> str:
    return _doc() + f"\n## 2026-12-23 — {decision}\n\n{reason}\n"


def test_decision_limits() -> None:
    check = _load().check_decisions
    assert check(_decisions("Keep it short", "A short reason.")) == []
    assert check(_decisions("word " * 16, "A short reason."))
    assert check(_decisions("Keep it short", "word " * 51))
    assert check(_doc() + "\n## 2026-12-23 — Two paragraphs\n\nOne.\n\nTwo.\n")


def test_repository_docs_are_valid() -> None:
    module = _load()
    root = SCRIPT.parents[1]
    paths = [
        "README.md",
        *sorted(p.relative_to(root).as_posix() for p in (root / "docs").glob("*.md")),
    ]
    for path in paths:
        text = (root / path).read_text(encoding="utf-8")
        assert module.check_metadata(text, False, TODAY) == [], path
    decisions = (root / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    assert module.check_decisions(decisions) == []
