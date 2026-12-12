"""Shared FastAPI dependencies: database engine and authentication (spec api-access)."""

import logging
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import Engine

from farmtwin.api.errors import unauthorized
from farmtwin.config import Settings
from farmtwin.security import DEVICE_PREFIX, hash_token, hashes_match
from farmtwin.services import devices

log = logging.getLogger(__name__)


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


EngineDep = Annotated[Engine, Depends(get_engine)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def bearer_token(authorization: str | None) -> str:
    """The token from an `Authorization: Bearer <token>` header."""
    if authorization is None or not authorization.strip():
        raise unauthorized("missing_token", "Authorization header with a Bearer token required")
    scheme, _, token = authorization.strip().partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token or " " in token:
        raise unauthorized("invalid_token", "Malformed Authorization header")
    return token


def require_device(
    engine: EngineDep,
    authorization: Annotated[str | None, Header()] = None,
) -> devices.Device:
    token = bearer_token(authorization)
    with engine.connect() as conn:
        dev = devices.authenticate(conn, token)
    if dev is None:
        raise unauthorized("invalid_token", "Unknown or revoked device token")
    return dev


def check_admin_token(token: str, settings: Settings) -> bool:
    expected = settings.admin_token_sha256
    if not expected:
        log.warning("Admin request refused: FARMTWIN_ADMIN_TOKEN_SHA256 is not configured")
        return False
    if token.startswith(DEVICE_PREFIX):
        return False
    return hashes_match(hash_token(token), expected)


def require_admin(
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    if not check_admin_token(bearer_token(authorization), settings):
        raise unauthorized("invalid_token", "Invalid admin token")


DeviceDep = Annotated[devices.Device, Depends(require_device)]
AdminDep = Depends(require_admin)
