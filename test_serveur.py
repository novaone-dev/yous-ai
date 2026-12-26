"""Yous AI — API server tests."""
import os
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_TMP = tempfile.mkdtemp()
os.environ["YOUS_DB_PATH"] = str(Path(_TMP) / "test.db")
os.environ["YOUS_LEADERBOARD"] = str(Path(_TMP) / "leaderboard.json")
os.environ["YOUS_REQUIRE_TLS"] = "false"

from serveur import app, db, hash_key, generate_key, init_db  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    yield


@pytest.fixture
def admin_key():
    raw = generate_key()
    key_id = secrets.token_hex(8)
    with db() as conn:
        conn.execute(
            "INSERT INTO api_keys (id, name, key_hash, role, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (key_id, "test", hash_key(raw), "admin",
             datetime.now(timezone.utc).isoformat()),
        )
    return raw


def test_health_public():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_leaderboard_public():
    r = client.get("/leaderboard")
    assert r.status_code == 200
    assert "entries" in r.json()


def test_protocol_public():
    r = client.get("/protocol/1.6")
    assert r.status_code == 200
    assert r.json()["version"] == "1.6"


def test_protocol_unknown():
    r = client.get("/protocol/9.9")
    assert r.status_code == 404


def test_submit_no_auth():
    r = client.post("/submit", json={})
    assert r.status_code == 401


def test_submit_invalid_key():
    r = client.post(
        "/submit", json={},
        headers={"Authorization": "Bearer ysk_invalidkey"},
    )
    assert r.status_code == 401


def test_admin_create_key(admin_key):
    r = client.post(
        "/admin/keys",
        json={"name": "test-eval", "role": "evaluator"},
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert r.status_code == 200
    assert r.json()["key"].startswith("ysk_")


def test_audit_requires_admin(admin_key):
    r = client.get(
        "/audit",
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert r.status_code == 200
    assert "logs" in r.json()