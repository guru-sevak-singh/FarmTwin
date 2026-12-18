"""Errors raised by services and turned into JSON responses by the API:
{"error": "<code>", "message": "<text>", ...details}."""

from typing import Any


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def not_found(what: str, key: object) -> ServiceError:
    return ServiceError(404, f"{what}_not_found", f"No {what.replace('_', ' ')} {key}")


def id_conflict(what: str, key: object) -> ServiceError:
    """Design D5: the same client id was sent with different content."""
    return ServiceError(
        409,
        "id_conflict",
        f"A {what.replace('_', ' ')} with id {key} already exists with different content",
        id=str(key),
    )
