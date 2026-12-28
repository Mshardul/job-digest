"""Accepted and rejected matches: wording, entry id and score, never an answer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from job_digest.wingman.matcher import question_key

LISTS = ("accepted", "rejected")
Item = dict[str, Any]


class FeedbackStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self) -> dict[str, list[Item]]:
        lists: dict[str, list[Item]] = {}
        for name in LISTS:
            path = self._directory / f"{name}.yaml"
            loaded = (
                yaml.safe_load(path.read_text(encoding="utf-8"))
                if path.exists()
                else None
            )
            lists[name] = list(loaded or [])
        return lists

    def accept(self, question: str, entry_id: str | None, score: float) -> None:
        self._put("accepted", question, entry_id, score)

    def reject(self, question: str, entry_id: str | None, score: float) -> None:
        self._put("rejected", question, entry_id, score)

    def assign(self, question: str, entry_id: str) -> None:
        found = self._find(question)
        self._put("accepted", question, entry_id, found[1]["score"] if found else 0.0)

    def move(self, question: str) -> None:
        found = self._find(question)
        if found is None:
            return
        name, item = found
        other = LISTS[1 - LISTS.index(name)]
        self._put(other, item["question"], item["entry"], item["score"])

    def remove(self, question: str) -> None:
        key = question_key(question)
        self._save(
            {
                name: [i for i in items if question_key(i["question"]) != key]
                for name, items in self.read().items()
            }
        )

    def _find(self, question: str) -> tuple[str, Item] | None:
        key = question_key(question)
        for name, items in self.read().items():
            for item in items:
                if question_key(item["question"]) == key:
                    return name, item
        return None

    def _put(
        self, name: str, question: str, entry_id: str | None, score: float
    ) -> None:
        if not question_key(question):
            return
        self.remove(question)
        lists = self.read()
        lists[name].append(
            {"question": question.strip(), "entry": entry_id, "score": round(score, 2)}
        )
        self._save(lists)

    def _save(self, lists: dict[str, list[Item]]) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        for name, items in lists.items():
            path = self._directory / f"{name}.yaml"
            path.write_text(
                yaml.safe_dump(items, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )
