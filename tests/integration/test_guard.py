from __future__ import annotations

import pytest

from tests.integration.guard import require_test_database


def test_accepts_test_database() -> None:
    require_test_database("postgresql+psycopg://u:p@localhost/jobdigest_test")


@pytest.mark.parametrize("name", ["neondb", "jobdigest", "test_jobs", ""])
def test_refuses_other_databases_without_leaking_the_url(name: str) -> None:
    with pytest.raises(RuntimeError) as caught:
        require_test_database(f"postgresql+psycopg://u:secret@host/{name}")
    assert "secret" not in str(caught.value)
