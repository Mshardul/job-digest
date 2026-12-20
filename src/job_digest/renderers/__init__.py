"""Renderers package for Job Digest."""

from job_digest.renderers.base import Renderer
from job_digest.renderers.compact import CompactRenderer
from job_digest.renderers.message import RenderedEmail
from job_digest.renderers.registry import (
    get_all_required_env,
    get_renderer,
    get_required_env,
    list_renderers,
    register_renderer,
)

register_renderer("compact", CompactRenderer)

__all__ = [
    "Renderer",
    "RenderedEmail",
    "CompactRenderer",
    "register_renderer",
    "get_renderer",
    "list_renderers",
    "get_required_env",
    "get_all_required_env",
]
