"""Exceptions raised by the Yous AI SDK."""


class YousAIError(Exception):
    """Base exception for all Yous AI SDK errors."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class AuthenticationError(YousAIError):
    """Raised on HTTP 401 (missing or invalid API key)."""


class ValidationError(YousAIError):
    """Raised on HTTP 400 or 422 (invalid request payload)."""


class NotFoundError(YousAIError):
    """Raised on HTTP 404 (resource not found)."""


class RateLimitError(YousAIError):
    """Raised on HTTP 429 (rate limit exceeded)."""

    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message, status_code=429)
        self.retry_after = retry_after


class ServerError(YousAIError):
    """Raised on HTTP 5xx (server-side failure)."""