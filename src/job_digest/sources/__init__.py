"""Sources package for Job Digest."""

from job_digest.sources.base import Source
from job_digest.sources.registry import (
    get_all_required_env,
    get_required_env,
    get_source,
    list_sources,
    register_source,
)

__all__ = [
    "Source",
    "register_source",
    "get_source",
    "list_sources",
    "get_required_env",
    "get_all_required_env",
]
