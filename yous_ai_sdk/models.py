"""Data models returned by the Yous AI API."""

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class HealthStatus:
    status: str
    protocol_version: str
    protocol_status: str
    protocol_name: Optional[str] = None


@dataclass
class ProtocolInfo:
    version: str
    constants: dict[str, Any] = field(default_factory=dict)


@dataclass
class LeaderboardEntry:
    model_name: str
    protocol_version: str
    mode: str
    nb_taches: int
    seed: int
    success_rate: float
    submitted_at: str
    report_hash: str
    model_version: Optional[str] = None


@dataclass
class Leaderboard:
    entries: list[LeaderboardEntry] = field(default_factory=list)


@dataclass
class SubmissionReceipt:
    status: str
    report_hash: str
    timestamp: str