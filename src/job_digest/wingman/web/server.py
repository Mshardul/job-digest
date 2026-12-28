"""The local server behind the Wingman page. It hands out the owner's answers."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from job_digest.local_server import (
    HTML_TYPE,
    MAX_BODY_BYTES,
    Response,
    authorize,
    error_response,
    json_response,
    make_server,
)
from job_digest.wingman.answers import AnswersError, AnswersFile, load_answers
from job_digest.wingman.matcher import question_key, top_candidates
from job_digest.wingman.web.inputs import FormResult, InputError
from job_digest.wingman.web.lists import FeedbackStore
from job_digest.wingman.web.review import Row, build_rows, profile_ids

__all__ = ["PAGE_PATH", "App", "make_server"]

logger = logging.getLogger(__name__)

PAGE_PATH = Path(__file__).with_name("page.html")


def _is_listed_wording(question: str, answers: AnswersFile) -> bool:
    candidates = top_candidates(question, answers, n=1).candidates
    return bool(candidates) and question_key(candidates[0].wording) == question_key(
        question
    )


class App:
    def __init__(
        self,
        answers_path: Path,
        token: str,
        port: int,
        read: Callable[[str], FormResult],
    ) -> None:
        self.answers_path = answers_path
        self.token = token
        self.port = port
        self._read = read
        self._store = FeedbackStore(answers_path.parent / "review")
        # One request at a time, so two clicks cannot overwrite each other's list.
        self._lock = threading.Lock()

    def handle(
        self, method: str, path: str, headers: Mapping[str, str] | Message, body: bytes
    ) -> Response:
        refusal = authorize(
            method,
            path,
            headers,
            port=self.port,
            token=self.token,
            token_header="X-Wingman-Token",
        )
        if refusal:
            return refusal
        url = urlsplit(path)
        if method == "GET" and url.path == "/":
            return 200, HTML_TYPE, PAGE_PATH.read_bytes()
        if len(body) > MAX_BODY_BYTES:
            return error_response(413, "The pasted input is too large (limit 5 MB).")
        with self._lock:
            try:
                return self._api(method, url.path, body)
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
        if method == "GET" and path == "/api/lists":
            return json_response(200, self._store.read())
        if method == "GET" and path == "/api/entries":
            answers = load_answers(self.answers_path)
            return json_response(
                200, [{"id": e.id, "question": e.question} for e in answers.entries]
            )
        if method == "POST" and path in ("/api/review", "/api/feedback"):
            try:
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                return error_response(400, "bad request")
            return self._review(data) if path == "/api/review" else self._feedback(data)
        return error_response(404, "not found")

    def _review(self, data: dict[str, Any]) -> Response:
        text, profile = data.get("input"), data.get("profile")
        if not isinstance(text, str) or not isinstance(profile, str | None):
            return error_response(400, "bad request")
        answers = load_answers(self.answers_path)
        result = self._read(text)
        rows = build_rows(result.questions, answers, profile)
        self._sync_lists(rows, answers)
        logger.info("wingman page: %d questions", len(rows))
        return json_response(
            200,
            {
                "rows": [asdict(row) for row in rows],
                "notes": list(result.notes),
                "profiles": profile_ids(answers),
            },
        )

    def _sync_lists(self, rows: list[Row], answers: AnswersFile) -> None:
        listed: set[str] = set()
        for items in self._store.read().values():
            for item in items:
                if _is_listed_wording(item["question"], answers):
                    self._store.remove(item["question"])
                else:
                    listed.add(question_key(item["question"]))
        for row in rows:
            key = question_key(row.question)
            if row.entry_id is None and key not in listed:
                self._store.reject(row.question, None, 0.0)
                listed.add(key)

    def _feedback(self, data: dict[str, Any]) -> Response:
        action, question = data.get("action"), data.get("question")
        entry_id, score = data.get("entry_id"), data.get("score", 0.0)
        if (
            not isinstance(question, str)
            or not isinstance(entry_id, str | None)
            or not isinstance(score, int | float)
        ):
            return error_response(400, "bad request")
        if action == "accept":
            # An exact wording is already in the answers file.
            if score < 1.0:
                self._store.accept(question, entry_id, score)
        elif action == "reject":
            self._store.reject(question, entry_id, score)
        elif action == "assign" and entry_id:
            self._store.assign(question, entry_id)
        elif action == "move":
            self._store.move(question)
        elif action == "remove":
            self._store.remove(question)
        else:
            return error_response(400, "bad request")
        return json_response(200, self._store.read())
