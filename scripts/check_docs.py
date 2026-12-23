"""Pre-commit hook: check document metadata and the decisions log.

Receives file paths as arguments. Checked files are README.md and the markdown
files directly under docs/. Each starts with a metadata block:

    ---
    role: truth | plan
    created: YYYY-MM-DD
    last_updated: YYYY-MM-DD
    status: open | dropped | accepted | done | archive   (plan files only)
    note: optional one line
    ---

A staged file must carry today's date in last_updated. docs/DECISIONS.md also
limits each entry: the decision to 15 words and the reason to 50.
"""

from __future__ import annotations

import re
import subprocess
import sys
from datetime import date
from pathlib import PurePosixPath

ROLES = ("truth", "plan")
STATUSES = ("open", "dropped", "accepted", "done", "archive")
KEYS = {"role", "created", "last_updated", "status", "note"}
DECISIONS = "docs/DECISIONS.md"
MAX_DECISION_WORDS = 15
MAX_REASON_WORDS = 50
ENTRY = re.compile(r"^## (\d{4}-\d{2}-\d{2}) — (.+)$")


def is_checked(path: str) -> bool:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if parts == ("README.md",):
        return True
    return len(parts) == 2 and parts[0] == "docs" and parts[1].endswith(".md")


def parse_metadata(text: str) -> tuple[dict[str, str], str]:
    """Return the metadata fields and the body, or raise ValueError."""
    lines = text.split("\n")
    if lines[0] != "---":
        raise ValueError("file does not start with a metadata block")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise ValueError("metadata block is not closed") from None
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if not sep or not key.strip():
            raise ValueError(f"metadata line is not 'key: value': {line!r}")
        fields[key.strip()] = value.strip()
    return fields, "\n".join(lines[end + 1 :])


def _valid_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def check_metadata(text: str, staged: bool, today: date) -> list[str]:
    try:
        fields, _ = parse_metadata(text)
    except ValueError as error:
        return [str(error)]
    problems: list[str] = []
    for key in sorted(set(fields) - KEYS):
        problems.append(f"unknown metadata field: {key}")
    role = fields.get("role", "")
    if role not in ROLES:
        problems.append(f"role must be one of {', '.join(ROLES)}")
    created = _valid_date(fields.get("created", ""))
    updated = _valid_date(fields.get("last_updated", ""))
    if created is None:
        problems.append("created must be a date, YYYY-MM-DD")
    if updated is None:
        problems.append("last_updated must be a date, YYYY-MM-DD")
    if created and updated and updated < created:
        problems.append("last_updated is earlier than created")
    if updated and staged and updated != today:
        problems.append(f"last_updated must be {today.isoformat()} in a changed file")
    if role == "plan" and fields.get("status", "") not in STATUSES:
        problems.append(f"a plan needs status: one of {', '.join(STATUSES)}")
    if role == "truth" and "status" in fields:
        problems.append("a truth file has no status")
    return problems


def check_decisions(text: str) -> list[str]:
    """Check the word limits of every entry in the decisions log."""
    _, body = parse_metadata(text)
    problems: list[str] = []
    lines = body.split("\n")
    index = 0
    while index < len(lines):
        match = ENTRY.match(lines[index])
        index += 1
        if not match:
            continue
        decision = match.group(2)
        paragraph: list[str] = []
        while index < len(lines) and not lines[index].startswith("## "):
            if lines[index].strip():
                paragraph.append(lines[index].strip())
            index += 1
        words = len(decision.split())
        if words > MAX_DECISION_WORDS:
            problems.append(f"{match.group(1)}: decision has {words} words")
        if len(paragraph) != 1:
            problems.append(f"{match.group(1)}: the reason must be one paragraph")
            continue
        reason_words = len(paragraph[0].split())
        if reason_words > MAX_REASON_WORDS:
            problems.append(f"{match.group(1)}: reason has {reason_words} words")
    return problems


def staged_files() -> set[str]:
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=AM"],
        capture_output=True,
        text=True,
        check=False,
    )
    return set(result.stdout.split("\n")) if result.returncode == 0 else set()


def main(argv: list[str]) -> int:
    staged = staged_files()
    today = date.today()
    failed = False
    for path in argv:
        if not is_checked(path):
            continue
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        problems = check_metadata(text, path in staged, today)
        if not problems and path == DECISIONS:
            problems = check_decisions(text)
        for problem in problems:
            print(f"{path}: {problem}", file=sys.stderr)
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
