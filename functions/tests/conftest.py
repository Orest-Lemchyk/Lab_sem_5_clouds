import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

os.environ.setdefault("API_KEY", "test-key")
os.environ.setdefault("QUEUE_URL", "https://sqs.local/queue")

import pytest


@pytest.fixture
def db_env(monkeypatch):
    if not os.getenv("TEST_DB_HOST"):
        pytest.skip("set TEST_DB_HOST, TEST_DB_USER, TEST_DB_PASSWORD, TEST_DB_NAME to run database tests")
    monkeypatch.setenv("DB_HOST", os.environ["TEST_DB_HOST"])
    monkeypatch.setenv("DB_PORT", os.getenv("TEST_DB_PORT", "3306"))
    monkeypatch.setenv("DB_USER", os.environ["TEST_DB_USER"])
    monkeypatch.setenv("DB_PASSWORD", os.environ["TEST_DB_PASSWORD"])
    monkeypatch.setenv("DB_NAME", os.environ["TEST_DB_NAME"])
    from common import db

    db.reset_conn()
    db._schema_ready = False
    conn = db.get_conn()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM measurements")
    conn.commit()
    yield db
    db.reset_conn()
