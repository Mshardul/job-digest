"""Sources package for Job Digest."""

from job_digest.sources.base import Source
from job_digest.sources.himalayas import HimalayasSource
from job_digest.sources.jobicy import JobicySource
from job_digest.sources.registry import (
    get_all_required_env,
    get_required_env,
    get_source,
    list_sources,
    register_source,
)
from job_digest.sources.remoteok import RemoteOkSource
from job_digest.sources.wwr import WwrSource

register_source("himalayas", HimalayasSource, set())
register_source("jobicy", JobicySource, set())
register_source("remoteok", RemoteOkSource, set())
register_source("wwr", WwrSource, set())

__all__ = [
    "Source",
    "HimalayasSource",
    "JobicySource",
    "RemoteOkSource",
    "WwrSource",
    "register_source",
    "get_source",
    "list_sources",
    "get_required_env",
    "get_all_required_env",
]
