import os

import psycopg
import pytest

# 必须在导入应用模块前设置配置
os.environ.setdefault("DATABASE_URL", "postgresql://wangxu@127.0.0.1:15432/wangxu_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:16379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-test")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
os.environ.setdefault("SEED_DEMO", "false")

from core.bootstrap import migrate  # noqa: E402
from core.config import DATABASE_URL  # noqa: E402
from core.db import transaction  # noqa: E402
from core.passwords import encode_password  # noqa: E402

WIPE_TABLES = [
    "allocation_lines", "allocation_sets", "allocation_batches", "part_copies",
    "printed_rehearsals", "actual_voice_parts", "rehearsal_rankings",
    "rehearsal_ballots", "rehearsal_candidates", "rehearsals",
    "edition_authorizations", "evaluator_anchors", "score_editions",
    "fictional_pieces", "audit_events", "jobs", "users",
]


def _ensure_database():
    base = DATABASE_URL.rsplit("/", 1)[0] + "/postgres"
    with psycopg.connect(base, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_database WHERE datname='wangxu_test'").fetchone() is None:
            conn.execute("CREATE DATABASE wangxu_test")


@pytest.fixture(scope="session", autouse=True)
def schema():
    _ensure_database()
    migrate()
    yield


@pytest.fixture()
def db():
    with transaction() as conn:
        for table in WIPE_TABLES:
            conn.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
        for role in ("admin", "operator", "viewer"):
            conn.execute(
                "INSERT INTO users(username,password,role) VALUES (%s,%s,%s)",
                (role, encode_password(f"pw-{role}"), role),
            )
    yield
