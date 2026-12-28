from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, insert, inspect, select
from tests.unit.processing.helpers import make_job

from job_digest.storage.schema import alembic_ini_path
from job_digest.storage.tables import FillAttemptTable, JobTable
from job_digest.wingman.fill.store import FillAttempt, FillStore, FillStoreError

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def _attempt(**overrides: object) -> FillAttempt:
    values: dict[str, object] = {
        "user_id": "owner",
        "profile_id": "backend",
        "job_id": 7,
        "run_id": "20261224T120000Z",
        "host": "jobs.example.com",
        "live": True,
        "outcome": "applied",
        "started_at": NOW,
        "ended_at": NOW + timedelta(seconds=42),
        "humanizer": "normal@v1",
        "seed": 1234,
        "fields_match": 5,
        "fields_unsure": 1,
        "fields_no_match": 2,
        "blockers": ("login",),
    }
    values.update(overrides)
    return FillAttempt(**values)  # type: ignore[arg-type]


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'wingman.db'}"


def _add_jobs(db_url: str, *ids: int) -> None:
    rows = [
        {
            **make_job(source_job_id=str(job_id)).model_dump(),
            "id": job_id,
        }
        for job_id in ids
    ]
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(insert(JobTable), rows)
    engine.dispose()


def test_add_and_read_back(db_url: str) -> None:
    store = FillStore.open(db_url)
    _add_jobs(db_url, 7, 8)
    store.add(_attempt())
    store.add(_attempt(job_id=8, outcome="skipped", blockers=()))
    engine = create_engine(db_url)
    with engine.connect() as conn:
        rows = conn.execute(
            select(FillAttemptTable).order_by(FillAttemptTable.id)
        ).all()
    engine.dispose()
    store.close()
    assert [row.job_id for row in rows] == [7, 8]
    first = rows[0]
    assert first.user_id == "owner"
    assert first.profile_id == "backend"
    assert first.host == "jobs.example.com"
    assert first.live is True
    assert first.humanizer == "normal@v1"
    assert first.seed == 1234
    assert (first.fields_match, first.fields_unsure, first.fields_no_match) == (5, 1, 2)
    assert first.blockers == ["login"]
    assert rows[1].blockers == []


def test_unknown_outcome_is_refused() -> None:
    with pytest.raises(ValueError, match="outcome"):
        _attempt(outcome="submitted")


def test_dry_run_with_seed_or_humanizer_is_refused() -> None:
    with pytest.raises(ValueError, match="dry"):
        _attempt(live=False)
    with pytest.raises(ValueError, match="dry"):
        _attempt(live=False, humanizer=None)
    assert _attempt(live=False, humanizer=None, seed=None).live is False


def test_live_run_needs_humanizer_and_seed() -> None:
    with pytest.raises(ValueError, match="live"):
        _attempt(humanizer=None, seed=None)


def test_negative_counts_and_backwards_times_are_refused() -> None:
    with pytest.raises(ValueError, match="count"):
        _attempt(fields_match=-1)
    with pytest.raises(ValueError, match="time"):
        _attempt(ended_at=NOW - timedelta(seconds=1))


def test_attempt_holds_no_form_text() -> None:
    names = {field.name for field in dataclasses.fields(FillAttempt)}
    assert names == {
        "user_id",
        "profile_id",
        "job_id",
        "run_id",
        "host",
        "live",
        "outcome",
        "started_at",
        "ended_at",
        "humanizer",
        "seed",
        "fields_match",
        "fields_unsure",
        "fields_no_match",
        "blockers",
    }


def test_failed_write_raises_a_clear_error_without_the_url(db_url: str) -> None:
    store = FillStore.open(db_url)
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE fill_attempts")
    engine.dispose()
    with pytest.raises(FillStoreError) as info:
        store.add(_attempt())
    assert db_url not in str(info.value)
    store.close()


def test_migration_upgrades_and_downgrades(db_url: str) -> None:
    config = Config(str(alembic_ini_path()))
    config.set_main_option("sqlalchemy.url", db_url)
    config.attributes["database_url"] = db_url
    command.upgrade(config, "head")
    engine = create_engine(db_url)
    inspector = inspect(engine)
    assert "fill_attempts" in inspector.get_table_names()
    columns = {c["name"] for c in inspector.get_columns("fill_attempts")}
    assert {"user_id", "profile_id", "job_id", "run_id", "host", "blockers"} <= columns
    command.downgrade(config, "c4b8e2a91d70")
    assert "fill_attempts" not in inspect(engine).get_table_names()
    engine.dispose()


def test_migration_follows_the_given_url_not_database_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = f"sqlite:///{tmp_path / 'other.db'}"
    wingman = f"sqlite:///{tmp_path / 'wingman.db'}"
    monkeypatch.setenv("DATABASE_URL", other)
    FillStore.open(wingman).close()
    assert (tmp_path / "wingman.db").exists()
    assert not (tmp_path / "other.db").exists()
