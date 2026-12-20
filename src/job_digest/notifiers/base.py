"""Notifier protocol for Job Digest."""

from __future__ import annotations

from typing import Protocol

from job_digest.renderers.message import RenderedEmail


class Notifier(Protocol):
    def send(self, to: str, email: RenderedEmail) -> None: ...
