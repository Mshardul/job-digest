"""Storage package for Job Digest."""

from job_digest.storage.base import (
    JobEvaluation,
    JobStoreFailure,
    RunRecord,
    SentRecord,
    Storage,
    UpsertJobsResult,
)
from job_digest.storage.registry import (
    get_all_required_env,
    get_required_env,
    get_storage,
    list_storages,
    register_storage,
)
from job_digest.storage.sqlalchemy_store import SQLAlchemyStore

register_storage("sqlalchemy", SQLAlchemyStore, {"DATABASE_URL"})

__all__ = [
    "Storage",
    "JobEvaluation",
    "JobStoreFailure",
    "UpsertJobsResult",
    "SentRecord",
    "RunRecord",
    "register_storage",
    "get_storage",
    "list_storages",
    "get_required_env",
    "get_all_required_env",
    "SQLAlchemyStore",
]
