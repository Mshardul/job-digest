"""Rendered email payload."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class RenderedEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str
    text: str
    html: str
