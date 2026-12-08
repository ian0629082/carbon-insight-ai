"""Test database setup.

By default tests run against a throw-away SQLite file, so `pytest` works without
Docker. Set TEST_DATABASE_URL to run the same tests against PostgreSQL (CI does this).
The schema is always created through the real Alembic migrations, so the migrations
themselves are tested too.
"""

import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{_tmp.as_posix()}")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import SessionLocal, engine  # noqa: E402
from app.seed import seed_reference_data  # noqa: E402

API_DIR = Path(__file__).resolve().parents[1]
DATA_TABLES = [
    "classification_suggestions",
    "qa_logs",
    "knowledge_chunks",
    "knowledge_documents",
    "extractions",
    "source_documents",
    "activity_records",
    "sites",
    "departments",
    "companies",
    "import_batches",
]


@pytest.fixture(scope="session", autouse=True)
def database():
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    with SessionLocal() as session:
        seed_reference_data(session)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables():
    """Each test starts with no companies or records (reference data stays)."""
    yield
    with engine.begin() as conn:
        for table in DATA_TABLES:
            conn.execute(text(f"DELETE FROM {table}"))
