"""Helpers shared by the planning routes."""

from fastapi import Response


def created_status(response: Response, created: bool) -> None:
    """201 for a new row; 200 when a retried request found the existing one (D5)."""
    response.status_code = 201 if created else 200
