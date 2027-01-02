"""
Yous AI SDK — Python client for the Yous AI Protocol 1.6 API.

Usage:
    from yous_ai_sdk import YousAI

    client = YousAI(api_key="ysk_...")
    print(client.health())
    print(client.leaderboard())
    print(client.protocol("1.6"))
"""

from .client import YousAI
from .exceptions import (
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    ServerError,
    ValidationError,
    YousAIError,
)

__version__ = "0.1.0"

__all__ = [
    "YousAI",
    "YousAIError",
    "AuthenticationError",
    "NotFoundError",
    "RateLimitError",
    "ServerError",
    "ValidationError",
]