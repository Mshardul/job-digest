from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "block_private_files.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("block_private_files", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_private_folder_is_blocked() -> None:
    is_blocked = _load().is_blocked
    assert is_blocked("private/answers.yaml")
    assert is_blocked("private/questions/example.yaml")
    assert is_blocked("private/cv.pdf")


def test_examples_and_existing_rules_unchanged() -> None:
    is_blocked = _load().is_blocked
    assert not is_blocked("private.example/answers.example.yaml")
    assert not is_blocked("profile.example.yaml")
    assert is_blocked("review/backend-lead.csv")
    assert is_blocked("review/dupes.txt")
    assert is_blocked("profile.yaml")
