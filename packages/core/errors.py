"""Error taxonomy.

The worker decides *whether* to retry purely from the exception class, so every
adapter must translate provider-specific failures into one of these.
"""

from __future__ import annotations


class PlatformError(Exception):
    """Base class. `retryable` drives the retry policy."""

    retryable: bool = False
    code: str = "platform_error"

    def __init__(self, message: str = "", *, stage: str | None = None, detail: dict | None = None):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.stage = stage
        self.detail = detail or {}


class TransientError(PlatformError):
    """HTTP 429 / 5xx / provider hiccup -> exponential backoff + jitter."""

    retryable = True
    code = "transient"


class ProviderTimeout(TransientError):
    """Network timeout -> bounded retries."""

    code = "timeout"


class IndexUnavailable(TransientError):
    """Search engine transiently unavailable -> retry idempotent upsert."""

    code = "index_unavailable"


class PermanentError(PlatformError):
    """Never retried. The job goes to FAILED with an actionable message."""

    code = "permanent"


class InvalidDocumentError(PermanentError):
    code = "invalid_document"


class MalformedOutputError(PlatformError):
    """Parser produced output that fails the Normalized Document contract.

    Retried exactly once (a different parser path may succeed), then manual review.
    """

    retryable = True
    max_attempts = 1
    code = "malformed_output"


class SecurityError(PlatformError):
    """Permission denied. Never retried, always audited."""

    code = "permission_denied"


class NotFoundError(PlatformError):
    code = "not_found"


class ConflictError(PlatformError):
    code = "conflict"


class InvalidStateTransition(PermanentError):
    code = "invalid_state_transition"

    def __init__(self, current: str, new: str):
        super().__init__(f"illegal job transition {current} -> {new}")
        self.current = current
        self.new = new
