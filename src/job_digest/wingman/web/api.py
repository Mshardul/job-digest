"""The Wingman half of the local app. It hands out the owner's answers."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from job_digest.local_server import Response, error_response, json_response
from job_digest.wingman.answers import (
    AnswerEntry,
    AnswersError,
    AnswersFile,
    load_answers,
)
from job_digest.wingman.matcher import question_key, top_candidates
from job_digest.wingman.web.inputs import FormResult, InputError
from job_digest.wingman.web.lists import Item, QuestionStore
from job_digest.wingman.web.review import build_rows, profile_ids
from job_digest.wingman.writer import (
    AddEntry,
    AddVariant,
    Change,
    SetAnswer,
    change_answers,
)

logger = logging.getLogger(__name__)


def _is_listed_wording(question: str, answers: AnswersFile) -> bool:
    candidates = top_candidates(question, answers, n=1).candidates
    return bool(candidates) and question_key(candidates[0].wording) == question_key(
        question
    )


def _list_problem(exc: Exception) -> str:
    if isinstance(exc, AnswersError):
        return str(exc)
    return f"the review list could not be updated ({type(exc).__name__})."


class _BadRequest(Exception):
    pass


def _str(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _BadRequest
    return value


def _new_entry(fields: object) -> AddEntry:
    if not isinstance(fields, dict):
        raise _BadRequest
    try:
        AnswerEntry.model_validate(fields)
    except ValidationError as exc:
        # Field names and rules only, never what was typed.
        problems = [
            f"{error['loc'][0] if error['loc'] else 'entry'}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)
        ]
        raise AnswersError("Not saved. " + "; ".join(problems)) from None
    return AddEntry(fields)


def _changes(raw: object) -> tuple[list[Change], list[tuple[str, dict[str, Any]]]]:
    """The file changes, and what each one settles in the review list."""
    if not isinstance(raw, list) or not raw:
        raise _BadRequest
    changes: list[Change] = []
    settled: list[tuple[str, dict[str, Any]]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise _BadRequest
        kind = item.get("type")
        if kind == "variant":
            question, entry_id = _str(item.get("question")), _str(item.get("entry_id"))
            changes.append(AddVariant(entry_id, question))
            settled.append((question, {"entry": entry_id, "kind": "match"}))
        elif kind == "answer":
            entry_id, profile = _str(item.get("entry_id")), item.get("profile")
            if profile is not None:
                profile = _str(profile)
            changes.append(SetAnswer(entry_id, _str(item.get("answer")), profile))
            if item.get("remember"):
                question = _str(item.get("question"))
                changes.append(AddVariant(entry_id, question))
                settled.append((question, {"entry": entry_id, "kind": "match"}))
        elif kind == "entry":
            change = _new_entry(item.get("fields"))
            changes.append(change)
            entry_id = change.fields["id"]
            settled.append((_str(item.get("question")), {"entry": entry_id}))
        else:
            raise _BadRequest
    return changes, settled


class WingmanApi:
    PATHS = frozenset(
        {"/api/review", "/api/pairs", "/api/entries", "/api/decide", "/api/save"}
    )

    def __init__(self, answers_path: Path, read: Callable[[str], FormResult]) -> None:
        self.answers_path = answers_path
        self._read = read
        folder = answers_path.parent
        self._store = QuestionStore(folder / "review", folder / "unmatched.yaml")
        # One request at a time, so two clicks cannot overwrite each other.
        self._lock = threading.Lock()

    def api(self, method: str, path: str, body: bytes) -> Response:
        with self._lock:
            try:
                return self._api(method, path, body)
            except _BadRequest:
                return error_response(400, "bad request")
            except (AnswersError, InputError) as exc:
                return error_response(422, str(exc))
            except (OSError, yaml.YAMLError) as exc:
                return error_response(
                    422, f"Could not use a file ({type(exc).__name__})."
                )
            except Exception as exc:
                # The message can hold text from the answers file.
                name = type(exc).__name__
                logger.error("wingman page request failed: %s", name)
                return error_response(500, f"Something went wrong ({name}).")

    def _api(self, method: str, path: str, body: bytes) -> Response:
        if method == "GET" and path == "/api/pairs":
            return json_response(200, {"pairs": self._pairs()})
        if method == "GET" and path == "/api/entries":
            return json_response(200, self._entries())
        posts = {
            "/api/review": self._review,
            "/api/decide": self._decide,
            "/api/save": self._save,
        }
        if method == "POST" and path in posts:
            try:
                data = json.loads(body)
            except ValueError:
                raise _BadRequest from None
            if not isinstance(data, dict):
                raise _BadRequest
            return posts[path](data)
        return error_response(404, "not found")

    def _entries(self) -> dict[str, Any]:
        answers = load_answers(self.answers_path)
        return {
            "entries": [{"id": e.id, "question": e.question} for e in answers.entries],
            "profiles": profile_ids(answers),
        }

    def _pairs(self) -> list[Item]:
        """The review list, without the undecided questions already answered."""
        items = self._store.read()
        if not items:
            return []
        answers = load_answers(self.answers_path)
        # Hidden rather than removed: unmatched.yaml would only add it back.
        return [
            item
            for item in items
            if item["state"] != "undecided"
            or not _is_listed_wording(item["question"], answers)
        ]

    def _review(self, data: dict[str, Any]) -> Response:
        text, profile = data.get("input"), data.get("profile")
        if not isinstance(text, str) or not isinstance(profile, str | None):
            raise _BadRequest
        answers = load_answers(self.answers_path)
        result = self._read(text)
        rows = build_rows(result.questions, answers, profile)
        notes = list(result.notes)
        try:
            for row in rows:
                if not row.exact:
                    self._store.record(
                        row.question, row.entry_id, row.score, "answer form"
                    )
        except (AnswersError, OSError, yaml.YAMLError) as exc:
            # The answers still matter more than the list of what to review.
            notes.append(_list_problem(exc))
        logger.info("wingman page: %d questions", len(rows))
        return json_response(
            200,
            {
                "rows": [asdict(row) for row in rows],
                "notes": notes,
                "profiles": profile_ids(answers),
            },
        )

    def _decide(self, data: dict[str, Any]) -> Response:
        questions = data.get("questions")
        if not isinstance(questions, list) or not questions:
            raise _BadRequest
        questions = [_str(question) for question in questions]
        state, kind, entry = data.get("state"), data.get("kind"), data.get("entry")
        fields: dict[str, Any] = {}
        if state is not None:
            if state not in ("undecided", "rejected"):
                raise _BadRequest
            fields["state"] = state
        if kind is not None:
            if kind != "new":
                raise _BadRequest
            fields["kind"] = kind
        if entry is not None:
            fields["entry"] = _str(entry)
        if not fields:
            raise _BadRequest
        self._store.change(questions, **fields)
        return json_response(200, {"pairs": self._pairs()})

    def _save(self, data: dict[str, Any]) -> Response:
        write = data.get("write")
        if not isinstance(write, bool):
            raise _BadRequest
        changes, settled = _changes(data.get("changes"))
        preview = change_answers(self.answers_path, changes, write)
        if not write:
            return json_response(200, {"preview": preview})
        logger.info("wingman page: %d answer changes saved", len(changes))
        saved = {"preview": preview, **self._entries()}
        try:
            for question, fields in settled:
                self._store.record(question, fields["entry"], 0.0, "answer form")
                self._store.change([question], state="approved", **fields)
            saved["pairs"] = self._pairs()
        except (AnswersError, OSError, yaml.YAMLError) as exc:
            # The answers are stored, so this must not read as a failed save.
            saved["warning"] = "Saved, but " + _list_problem(exc)
        return json_response(200, saved)
