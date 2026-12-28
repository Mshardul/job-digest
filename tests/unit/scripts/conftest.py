from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

# One line per call, arguments tab-separated, so quoting mistakes are visible.
LOG_CALL = """#!/bin/sh
{{ printf '%s' {name}; for a in "$@"; do printf '\\t%s' "$a"; done; echo; }} >> {log}
"""


class Repo:
    """A throwaway copy of the make targets with stand-in external tools."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin = root / "bin"
        self.log = root / "calls.log"
        shutil.copy(ROOT / "Makefile", root / "Makefile")
        scripts = ROOT / "scripts" / "make"
        if scripts.is_dir():
            shutil.copytree(scripts, root / "scripts" / "make")
        self.bin.mkdir()
        for name in ("uv", "gh", "docker"):
            self.stub(name)

    def stub(self, name: str, body: str = "") -> None:
        path = self.bin / name
        path.write_text(LOG_CALL.format(name=name, log=f"'{self.log}'") + body + "\n")
        path.chmod(0o755)

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [line.split("\t") for line in self.log.read_text().splitlines()]

    def run(
        self,
        *args: str,
        env: dict[str, str] | None = None,
        tty_input: str | None = None,
        pipe_input: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command = ["make", "--no-print-directory", "-C", str(self.root), *args]
        clean = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.root),
            **(env or {}),
        }
        if tty_input is None:
            return subprocess.run(
                command,
                env=clean,
                input=pipe_input or "",
                capture_output=True,
                text=True,
                timeout=30,
            )
        controller, terminal = os.openpty()
        try:
            os.write(controller, tty_input.encode())
            return subprocess.run(
                command,
                env=clean,
                stdin=terminal,
                capture_output=True,
                text=True,
                timeout=30,
            )
        finally:
            os.close(controller)
            os.close(terminal)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)
