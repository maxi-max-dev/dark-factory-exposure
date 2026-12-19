"""The refusals the service answers with.

Every error is `{"error": {"code": ..., "message": ...}}` with the status the spec
gives for that case (spec §4).
"""


class ApiError(Exception):
    """A refusal: the status to answer with, the code to name, and a text for why."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def unauthenticated(message: str = "a bearer token is required") -> ApiError:
    """A missing or unknown token (spec §5)."""
    return ApiError(401, "unauthenticated", message)


def forbidden(message: str = "this caller may not do that") -> ApiError:
    """A known token that may not make the call (spec §5)."""
    return ApiError(403, "forbidden", message)


def not_found(message: str = "there is no such thing") -> ApiError:
    """An unknown id in a path (spec §4)."""
    return ApiError(404, "not_found", message)


def validation_failed(message: str = "the request is not valid") -> ApiError:
    """A malformed body, a missing field, a wrong type or a value out of range (spec §4)."""
    return ApiError(422, "validation_failed", message)


def stale_time(message: str = "that day is older than the last accepted one") -> ApiError:
    """A day below the highest day the service has accepted (spec §3)."""
    return ApiError(409, "stale_time", message)


def token_taken(message: str = "that token has been held before") -> ApiError:
    """A token that any caller holds or has held (spec §5)."""
    return ApiError(409, "token_taken", message)
