"""Questions waiting for a decision: wording, entry id and score, never an answer."""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml

from job_digest.wingman.answers import AnswersError
from job_digest.wingman.matcher import UNSURE_THRESHOLD, question_key

STATES = ("undecided", "approved", "rejected")
Item = dict[str, Any]


@contextmanager
def _reading(path: Path) -> Iterator[None]:
    """Name the file that could not be used, never what is in it."""
    try:
        yield
    except (yaml.YAMLError, KeyError, TypeError, ValueError, AttributeError):
        raise AnswersError(
            f"{path.name}: cannot read this list. Fix or remove the file."
        ) from None


def _rows(path: Path, key: str | None = None) -> list[Any]:
    if not path.exists():
        return []
    with _reading(path):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if key is not None and data is not None:
            data = data.get(key)
        if data is not None and not isinstance(data, list):
            raise TypeError
        return data or []


def _stored(item: Any, path: Path) -> Item:
    with _reading(path):
        question_key(item["question"])
        if item["state"] not in STATES or not isinstance(item["question"], str):
            raise ValueError
        float(item["score"])
        item["kind"], item["entry"], item["seen_on"]
        return dict(item)


def _item(
    question: str,
    entry: str | None,
    score: float,
    seen_on: str,
    state: str = "undecided",
    kind: str | None = None,
) -> Item:
    close = entry is not None and score >= UNSURE_THRESHOLD
    return {
        "question": question.strip(),
        "entry": entry,
        "score": round(score, 2),
        "state": state,
        "kind": kind or ("match" if close else "new"),
        "seen_on": seen_on,
    }


class QuestionStore:
    def __init__(self, directory: Path, unmatched: Path) -> None:
        self._directory = directory
        self._path = directory / "questions.yaml"
        self._unmatched = unmatched

    def read(self) -> list[Item]:
        first = not self._path.exists()
        if first:
            items = self._legacy()
        else:
            items = [_stored(old, self._path) for old in _rows(self._path)]
        seen = {question_key(item["question"]) for item in items}
        added = False
        for old in _rows(self._unmatched, "unmatched"):
            with _reading(self._unmatched):
                question = str(old.get("question", ""))
                if not question_key(question) or question_key(question) in seen:
                    continue
                entry, score = old.get("closest"), float(old.get("score", 0.0))
                items.append(_item(question, entry, score, "command line"))
            seen.add(question_key(question))
            added = True
        if added or (first and items):
            self._save(items)
        return items

    def _legacy(self) -> list[Item]:
        """The two lists this file replaces. They are left where they are."""
        items: list[Item] = []
        for name in ("accepted", "rejected"):
            path = self._directory / f"{name}.yaml"
            for old in _rows(path):
                with _reading(path):
                    entry = old.get("entry")
                    # An accepted pair was never written to the answers file.
                    refused = name == "rejected" and entry
                    state = "rejected" if refused else "undecided"
                    kind = "match" if entry else "new"
                    score = float(old.get("score", 0.0))
                    items.append(
                        _item(old["question"], entry, score, "answer form", state, kind)
                    )
        return items

    def record(
        self, question: str, entry_id: str | None, score: float, seen_on: str
    ) -> None:
        items = self.read()
        key = question_key(question)
        if not key or any(question_key(i["question"]) == key for i in items):
            return
        self._save([*items, _item(question, entry_id, score, seen_on)])

    def change(self, questions: Sequence[str], **fields: Any) -> None:
        keys = {question_key(question) for question in questions}
        items = self.read()
        for item in items:
            if question_key(item["question"]) in keys:
                item.update(fields)
        self._save(items)

    def _save(self, items: list[Item]) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        # An interrupted write must not leave half a list behind.
        draft = self._path.with_name(self._path.name + ".tmp")
        draft.write_text(
            yaml.safe_dump(items, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        os.replace(draft, self._path)
