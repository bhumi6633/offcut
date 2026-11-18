import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

API_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def migrated_database():
    url = os.environ.get("OFFCUT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set OFFCUT_TEST_DATABASE_URL to a dedicated offcut_test_* PostgreSQL database.")
    parsed = make_url(url)
    if parsed.drivername != "postgresql+psycopg" or not (parsed.database or "").startswith("offcut_test_"):
        pytest.fail("Use a dedicated PostgreSQL database named offcut_test_*.")
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("OFFCUT_DATABASE_URL", url)
        command.upgrade(Config(str(API_ROOT / "alembic.ini")), "head")
        yield url
