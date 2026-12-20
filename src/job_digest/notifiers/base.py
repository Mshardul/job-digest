"""Notifier protocol for Job Digest."""

from __future__ import annotations

from typing import Protocol


class Notifier(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...
