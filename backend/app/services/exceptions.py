"""Domain exceptions raised by services; mapped to HTTP responses in app.api.errors.

Services must stay free of fastapi imports, so they signal failures with these
and the api layer translates them.
"""


class DomainError(Exception):
    """Base class for all service-layer errors."""


class DuplicateEmailError(DomainError):
    """Signup with an email that already has an account."""


class InvalidCredentialsError(DomainError):
    """Login with an unknown email or wrong password."""


class InvalidTokenError(DomainError):
    """Bearer token is malformed, tampered with, or expired."""


class NotFoundError(DomainError):
    """Requested resource does not exist."""

    def __init__(self, resource: str = "resource") -> None:
        super().__init__(resource)
        self.resource = resource


class NotOwnerError(DomainError):
    """Caller is not the owner of the resource they tried to modify."""


class InvalidInputError(DomainError):
    """Request was well-formed but semantically invalid (e.g. duplicate keys)."""

    def __init__(self, detail: str = "invalid input") -> None:
        super().__init__(detail)
        self.detail = detail


class FileTooLargeError(DomainError):
    """Uploaded file exceeds the size limit."""

    def __init__(self, detail: str = "file too large") -> None:
        super().__init__(detail)
        self.detail = detail


class UnsupportedMediaTypeError(DomainError):
    """Uploaded file's MIME type is not allowed."""

    def __init__(self, detail: str = "unsupported media type") -> None:
        super().__init__(detail)
        self.detail = detail


class TooManyAttachmentsError(DomainError):
    """Post or comment would exceed the attachment limit."""

    def __init__(self, detail: str = "too many attachments") -> None:
        super().__init__(detail)
        self.detail = detail


class AttachmentQuotaExceededError(DomainError):
    """An upload would exceed the caller's attachment count or byte quota."""

    def __init__(self, detail: str = "attachment storage quota exceeded") -> None:
        super().__init__(detail)
        self.detail = detail


class RateLimitError(DomainError):
    """Caller exceeded a request-rate limit for an endpoint.

    Carries ``retry_after`` (seconds until the current fixed window ends) so the
    api layer can set a ``Retry-After`` header on the 429.
    """

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"rate limit exceeded, retry after {retry_after}s")
        self.retry_after = retry_after


class QueueFullError(DomainError):
    """Analysis queue is at capacity; the caller should retry later."""


class QueueTimeoutError(DomainError):
    """Caller's wait for the analysis result expired.

    The job itself is NOT cancelled — it keeps running (queued or already
    in progress) and still populates the analysis cache, so a retry is
    likely to be a cache hit.
    """


class QueueShutdownError(DomainError):
    """The analysis queue stopped while the caller was waiting for its job.

    Unlike QueueTimeoutError the work is genuinely gone: the job was either
    still queued when the pool went away, or was cancelled mid-run. Nothing
    was cached, so a retry has to redo it — but the queue is stopping, so it
    is the caller's next request (after a restart) that will succeed.
    """
