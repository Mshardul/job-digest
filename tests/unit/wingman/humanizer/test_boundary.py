from __future__ import annotations

import ast
from pathlib import Path

HUMANIZER_DIR = (
    Path(__file__).resolve().parents[4] / "src" / "job_digest" / "wingman" / "humanizer"
)


def test_humanizer_has_no_playwright_or_job_digest_imports() -> None:
    files = sorted(HUMANIZER_DIR.rglob("*.py"))
    assert files, f"no Python files found under {HUMANIZER_DIR}"
    violations: list[str] = []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    if name == "playwright" or name.startswith("playwright."):
                        violations.append(f"{path.name}: imports {name}")
                    if name.startswith("job_digest") and not (
                        name == "job_digest.wingman.humanizer"
                        or name.startswith("job_digest.wingman.humanizer.")
                    ):
                        violations.append(f"{path.name}: imports {name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                name = node.module
                if name == "playwright" or name.startswith("playwright."):
                    violations.append(f"{path.name}: imports from {name}")
                if name.startswith("job_digest") and not (
                    name == "job_digest.wingman.humanizer"
                    or name.startswith("job_digest.wingman.humanizer.")
                ):
                    violations.append(f"{path.name}: imports from {name}")
    assert not violations, "; ".join(violations)
