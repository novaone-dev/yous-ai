"""Yous AI API client."""

import os
from typing import Any, Optional

import requests

from .exceptions import (
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    ServerError,
    ValidationError,
    YousAIError,
)
from .models import (
    HealthStatus,
    Leaderboard,
    LeaderboardEntry,
    ProtocolInfo,
    SubmissionReceipt,
)

DEFAULT_BASE_URL = "https://yous-ai.onrender.com"


class YousAI:
    """Client for the Yous AI Protocol 1.6 API.

    Args:
        api_key:  Bearer API key (or read from YOUS_API_KEY env var).
        base_url: Base URL of the API (default: https://yous-ai.onrender.com).
        timeout:  Request timeout in seconds (default: 30).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: int = 30,
    ):
        self.api_key = api_key or os.getenv("YOUS_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _headers(self, authenticated: bool = False) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if authenticated:
            if not self.api_key:
                raise AuthenticationError(
                    "No API key provided. Pass api_key=... or set YOUS_API_KEY env var."
                )
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = False,
        json: Optional[dict[str, Any]] = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        resp = self._session.request(
            method,
            url,
            headers=self._headers(authenticated=authenticated),
            json=json,
            timeout=self.timeout,
        )

        if resp.status_code == 401:
            raise AuthenticationError(_error_message(resp), status_code=401)
        if resp.status_code == 400 or resp.status_code == 422:
            raise ValidationError(_error_message(resp), status_code=resp.status_code)
        if resp.status_code == 404:
            raise NotFoundError(_error_message(resp), status_code=404)
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")
            raise RateLimitError(
                _error_message(resp),
                retry_after=int(retry_after) if retry_after else None,
            )
        if 500 <= resp.status_code < 600:
            raise ServerError(_error_message(resp), status_code=resp.status_code)

        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Public endpoints (no auth)
    # ------------------------------------------------------------------

    def health(self) -> HealthStatus:
        """GET /health — service status and protocol version."""
        data = self._request("GET", "/health")
        return HealthStatus(
            status=data["status"],
            protocol_version=data["protocol_version"],
            protocol_status=data["protocol_status"],
            protocol_name=data.get("protocol_name"),
        )

    def leaderboard(self) -> Leaderboard:
        """GET /leaderboard — verified scores."""
        data = self._request("GET", "/leaderboard")
        entries = [
            LeaderboardEntry(
                model_name=e["model_name"],
                protocol_version=e["protocol_version"],
                mode=e["mode"],
                nb_taches=e["nb_taches"],
                seed=e["seed"],
                success_rate=e["success_rate"],
                submitted_at=e["submitted_at"],
                report_hash=e["report_hash"],
                model_version=e.get("model_version"),
            )
            for e in data.get("entries", [])
        ]
        return Leaderboard(entries=entries)

    def protocol(self, version: str = "1.6") -> ProtocolInfo:
        """GET /protocol/{version} — full specification."""
        data = self._request("GET", f"/protocol/{version}")
        return ProtocolInfo(version=data["version"], constants=data.get("constants", {}))

    # ------------------------------------------------------------------
    # Authenticated endpoints
    # ------------------------------------------------------------------

    def submit(self, report: dict[str, Any]) -> SubmissionReceipt:
        """POST /submit — submit an evaluation report (requires evaluator role)."""
        data = self._request("POST", "/submit", authenticated=True, json=report)
        return SubmissionReceipt(
            status=data["status"],
            report_hash=data["report_hash"],
            timestamp=data["timestamp"],
        )

    def audit(self, limit: int = 100) -> dict[str, Any]:
        """GET /audit — export audit logs (requires admin role)."""
        return self._request("GET", f"/audit?limit={limit}", authenticated=True)


def _error_message(resp: requests.Response) -> str:
    """Extract a readable error message from a failed response."""
    try:
        payload = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}: {resp.text[:200]}"
    detail = payload.get("detail", payload)
    if isinstance(detail, dict):
        return detail.get("message") or detail.get("error") or str(detail)
    return str(detail)