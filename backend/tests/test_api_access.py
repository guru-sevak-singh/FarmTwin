import pytest

from farmtwin.api.deps import AdminDep, DeviceDep
from farmtwin.services import devices as device_service


@pytest.fixture
def app_with_probes(app):
    # Probe routes exercising the auth dependencies on their own; the real device and
    # admin endpoints have their own auth tests in their groups.
    @app.post("/api/device/_probe")
    def device_probe(dev: DeviceDep):
        return {"device_id": str(dev.id)}

    @app.get("/api/_admin_probe", dependencies=[AdminDep])
    def admin_probe():
        return {"ok": True}

    return app


@pytest.fixture
def probe_client(app_with_probes):
    from fastapi.testclient import TestClient

    with TestClient(app_with_probes) as c:
        yield c


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_valid_device_token_accepted(probe_client, new_device):
    dev, token = new_device()
    r = probe_client.post("/api/device/_probe", headers=bearer(token))
    assert r.status_code == 200 and r.json()["device_id"] == str(dev.id)


def test_missing_token(probe_client):
    r = probe_client.post("/api/device/_probe")
    assert r.status_code == 401
    assert r.json()["error"] == "missing_token"
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "header",
    ["Bearer ftd_doesnotexist", "Basic abc", "Bearer", "Bearer a b", "ftd_xyz"],
)
def test_wrong_or_malformed_token(probe_client, header):
    r = probe_client.post("/api/device/_probe", headers={"Authorization": header})
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_revoked_device_rejected(probe_client, new_device, engine):
    dev, token = new_device()
    with engine.begin() as conn:
        device_service.revoke(conn, str(dev.id))
    r = probe_client.post("/api/device/_probe", headers=bearer(token))
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_rotated_token(probe_client, new_device, engine):
    dev, old = new_device()
    with engine.begin() as conn:
        _, new = device_service.rotate(conn, str(dev.id))
    assert probe_client.post("/api/device/_probe", headers=bearer(old)).status_code == 401
    assert probe_client.post("/api/device/_probe", headers=bearer(new)).status_code == 200


def test_admin_token_accepted(probe_client, admin_headers):
    assert probe_client.get("/api/_admin_probe", headers=admin_headers).status_code == 200


def test_admin_endpoint_without_token(probe_client):
    r = probe_client.get("/api/_admin_probe")
    assert r.status_code == 401 and r.json()["error"] == "missing_token"


def test_device_token_on_admin_endpoint(probe_client, new_device):
    _, token = new_device()
    assert probe_client.get("/api/_admin_probe", headers=bearer(token)).status_code == 401


def test_admin_token_on_device_endpoint(probe_client, admin_headers):
    r = probe_client.post("/api/device/_probe", headers=admin_headers)
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_admin_refused_when_not_configured(engine, admin_headers):
    from fastapi.testclient import TestClient

    from farmtwin.api.main import create_app
    from farmtwin.config import Settings

    app = create_app(settings=Settings(_env_file=None, FARMTWIN_ENV="dev"), engine=engine)

    @app.get("/api/_admin_probe", dependencies=[AdminDep])
    def admin_probe():
        return {"ok": True}

    with TestClient(app) as c:
        assert c.get("/api/_admin_probe", headers=admin_headers).status_code == 401


def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert set(r.json()) == {"status", "version"}


# --- GET /api/device/me (device token self-check) ---------------------------------


def _parse_z(text):
    from datetime import datetime

    assert text.endswith("Z")
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_device_me_valid_token(client, new_device):
    from datetime import UTC, datetime, timedelta

    dev, token = new_device("Moto G45")
    r = client.get("/api/device/me", headers=bearer(token))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"device_id", "name", "server_time"}
    assert body["device_id"] == str(dev.id)
    assert body["name"] == "Moto G45"
    assert abs(_parse_z(body["server_time"]) - datetime.now(UTC)) < timedelta(seconds=30)


def test_device_me_missing_token(client):
    r = client.get("/api/device/me")
    assert r.status_code == 401 and r.json()["error"] == "missing_token"


def test_device_me_unknown_token(client):
    r = client.get("/api/device/me", headers=bearer("ftd_doesnotexist"))
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_device_me_revoked_token(client, new_device, engine):
    dev, token = new_device()
    with engine.begin() as conn:
        device_service.revoke(conn, str(dev.id))
    r = client.get("/api/device/me", headers=bearer(token))
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_device_me_admin_token_refused(client, admin_headers):
    r = client.get("/api/device/me", headers=admin_headers)
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_device_me_stores_nothing(client, new_device, engine):
    from sqlalchemy import text

    def snapshot():
        with engine.connect() as conn:
            counts = {
                t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
                for t in ("device", "gps_point", "walk", "upload_conflict")
            }
            row = (
                conn.execute(text("SELECT * FROM device WHERE id = :id"), {"id": dev.id})
                .mappings()
                .one()
            )
        return counts, dict(row)

    dev, token = new_device()
    before = snapshot()
    for _ in range(100):
        assert client.get("/api/device/me", headers=bearer(token)).status_code == 200
    assert snapshot() == before
