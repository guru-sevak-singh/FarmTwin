"""Browser access from the dashboard's address (spec api-access, change dashboard-3d)."""

import pytest
from fastapi.testclient import TestClient

from farmtwin.api.main import create_app

ORIGIN = "https://dash.example"


@pytest.fixture
def cors_client(engine, app_settings):
    settings = app_settings.model_copy(update={"dashboard_origins_raw": ORIGIN})
    with TestClient(create_app(settings, engine, listen_for_notifications=False)) as c:
        yield c


def preflight(client, origin, method="GET"):
    return client.options(
        "/api/units",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "authorization",
        },
    )


def test_dashboard_origin_allowed(cors_client, admin_headers):
    pre = preflight(cors_client, ORIGIN)
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == ORIGIN
    assert "authorization" in pre.headers["access-control-allow-headers"].lower()
    r = cors_client.get("/api/units", headers={**admin_headers, "Origin": ORIGIN})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-credentials" not in r.headers


def test_unknown_website_not_allowed(cors_client, admin_headers):
    assert (
        "access-control-allow-origin" not in preflight(cors_client, "https://evil.example").headers
    )
    r = cors_client.get("/api/units", headers={**admin_headers, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_writes_not_allowed_from_browsers(cors_client):
    assert preflight(cors_client, ORIGIN, "PUT").status_code == 400


def test_missing_token_error_is_readable(cors_client):
    r = cors_client.get("/api/units", headers={"Origin": ORIGIN})
    assert r.status_code == 401 and r.json()["error"] == "missing_token"
    assert r.headers["access-control-allow-origin"] == ORIGIN


def test_no_origin_header_unchanged(cors_client, admin_headers):
    r = cors_client.get("/api/units", headers=admin_headers)
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers


def test_none_configured_allows_no_origin(client, admin_headers):
    r = client.get("/api/units", headers={**admin_headers, "Origin": ORIGIN})
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers
