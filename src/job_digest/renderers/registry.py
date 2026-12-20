"""Renderer adapter registry for Job Digest."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from job_digest.renderers.base import Renderer


_adapters: dict[str, type[Renderer]] = {}
_required_env: dict[str, set[str]] = {}


def register_renderer(
    name: str, adapter: type[Renderer], required_env: set[str] | None = None
) -> None:
    _adapters[name] = adapter
    _required_env[name] = required_env or set()


def get_renderer(name: str) -> type[Renderer]:
    if name not in _adapters:
        raise ValueError(f"Unknown renderer adapter: {name}")
    return _adapters[name]


def list_renderers() -> list[str]:
    return list(_adapters.keys())


def get_required_env(name: str) -> set[str]:
    return _required_env.get(name, set())


def get_all_required_env(names: Iterable[str]) -> set[str]:
    required: set[str] = set()
    for name in names:
        required.update(get_required_env(name))
    return required
