"""Tests for the Yous AI SDK (mocked HTTP layer)."""

import pytest
import responses

from yous_ai_sdk import (
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    ValidationError,
    YousAI,
)

BASE = "https://yous-ai.onrender.com"


@pytest.fixture
def client():
    return YousAI(api_key="ysk_test", base_url=BASE)


@responses.activate
def test_health(client):
    responses.add(
        responses.GET,
        f"{BASE}/health",
        json={
            "status": "ok",
            "protocol_version": "1.6.0",
            "protocol_status": "frozen",
            "protocol_name": "Yous AI Physical Adaptation Benchmark",
        },
        status=200,
    )
    h = client.health()
    assert h.status == "ok"
    assert h.protocol_version == "1.6.0"
    assert h.protocol_status == "frozen"


@responses.activate
def test_leaderboard_empty(client):
    responses.add(
        responses.GET,
        f"{BASE}/leaderboard",
        json={"entries": []},
        status=200,
    )
    lb = client.leaderboard()
    assert lb.entries == []


@responses.activate
def test_protocol(client):
    responses.add(
        responses.GET,
        f"{BASE}/protocol/1.6",
        json={"version": "1.6", "constants": {"SEUIL_PX": 25.0}},
        status=200,
    )
    p = client.protocol("1.6")
    assert p.version == "1.6"
    assert p.constants["SEUIL_PX"] == 25.0


@responses.activate
def test_submit_success(client):
    responses.add(
        responses.POST,
        f"{BASE}/submit",
        json={
            "status": "accepted",
            "report_hash": "abc123",
            "timestamp": "2026-01-02T12:00:00Z",
        },
        status=200,
    )
    receipt = client.submit({"protocol_version": "1.6"})
    assert receipt.status == "accepted"
    assert receipt.report_hash == "abc123"


@responses.activate
def test_submit_unauthorized(client):
    responses.add(
        responses.POST,
        f"{BASE}/submit",
        json={"detail": {"error": "invalid_api_key", "message": "bad key"}},
        status=401,
    )
    with pytest.raises(AuthenticationError):
        client.submit({})


@responses.activate
def test_submit_invalid(client):
    responses.add(
        responses.POST,
        f"{BASE}/submit",
        json={"detail": {"error": "invalid_certificate", "message": "bad cert"}},
        status=400,
    )
    with pytest.raises(ValidationError):
        client.submit({})


@responses.activate
def test_rate_limited(client):
    responses.add(
        responses.POST,
        f"{BASE}/submit",
        json={"detail": {"error": "rate_limit_exceeded"}},
        status=429,
        headers={"Retry-After": "30"},
    )
    with pytest.raises(RateLimitError) as exc:
        client.submit({})
    assert exc.value.retry_after == 30


@responses.activate
def test_unknown_protocol(client):
    responses.add(
        responses.GET,
        f"{BASE}/protocol/9.9",
        json={"detail": "unknown"},
        status=404,
    )
    with pytest.raises(NotFoundError):
        client.protocol("9.9")


def test_no_api_key_submit():
    client = YousAI(api_key=None, base_url=BASE)
    with pytest.raises(AuthenticationError):
        client.submit({})