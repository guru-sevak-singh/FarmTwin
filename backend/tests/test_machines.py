import re
import uuid
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from farmtwin.cli import app as cli_app
from farmtwin.services import machines

runner = CliRunner()


@pytest.fixture
def cli(engine):
    def invoke(*args, input=None):
        return runner.invoke(cli_app, list(args), obj={"engine": engine}, input=input)

    return invoke


def uniq(prefix):
    return f"{prefix} {uuid.uuid4().hex[:6]}"


@pytest.fixture
def dev_name(new_device):
    dev, _ = new_device()
    return dev.name


def test_create_and_list_machine(cli):
    name = uniq("Swaraj 855")
    r = cli("machine", "create", name, "--type", "tractor", "--max-speed", "35")
    assert r.exit_code == 0, r.output
    out = cli("machine", "list").output
    assert name in out and "tractor" in out and "35 km/h" in out


def test_duplicate_machine_name_rejected(cli):
    name = uniq("Swaraj 855")
    cli("machine", "create", name, "--type", "tractor")
    r = cli("machine", "create", name, "--type", "tractor")
    assert r.exit_code == 1 and "already exists" in r.output


def test_assign_end_and_reassign_keeps_history(cli, dev_name):
    a, b = uniq("Tractor A"), uniq("Cultivator B")
    cli("machine", "create", a, "--type", "tractor")
    cli("machine", "create", b, "--type", "cultivator")
    assert cli("assign", "start", dev_name, a, "--from", "2026-11-01T00:00Z").exit_code == 0
    assert cli("assign", "end", dev_name, "--at", "2026-12-01T00:00Z").exit_code == 0
    r = cli("assign", "start", dev_name, b, "--from", "2026-12-01T00:00Z")
    assert r.exit_code == 0, r.output
    out = cli("assign", "list", "--device", dev_name).output
    assert out.index(a[:20]) < out.index(b[:20])
    assert "2026-12-01 00:00:00Z" in out and "open" in out


def test_overlap_for_same_device_names_the_conflict(cli, dev_name):
    a, b = uniq("Tractor A"), uniq("Tractor B")
    cli("machine", "create", a, "--type", "tractor")
    cli("machine", "create", b, "--type", "tractor")
    cli("assign", "start", dev_name, a, "--from", "2026-11-01T00:00Z")
    r = cli("assign", "start", dev_name, b, "--from", "2026-11-15T00:00Z")
    assert r.exit_code == 1
    assert a in r.output and "End it first" in r.output


def test_overlap_for_same_machine_rejected(cli, new_device):
    m = uniq("Tractor")
    cli("machine", "create", m, "--type", "tractor")
    d1, d2 = new_device()[0].name, new_device()[0].name
    cli("assign", "start", d1, m, "--from", "2026-11-01T00:00Z", "--until", "2026-11-10T00:00Z")
    r = cli("assign", "start", d2, m, "--from", "2026-11-05T00:00Z")
    assert r.exit_code == 1 and "machine's existing" in r.output
    # touching ranges are fine: [.., 10th) then [10th, ..)
    assert cli("assign", "start", d2, m, "--from", "2026-11-10T00:00Z").exit_code == 0


def test_time_without_offset_rejected(cli, dev_name):
    m = uniq("Tractor")
    cli("machine", "create", m, "--type", "tractor")
    r = cli("assign", "start", dev_name, m, "--from", "2026-11-01T06:00")
    assert r.exit_code != 0 and "offset" in r.output


def test_delete_with_confirmation(cli, dev_name):
    m = uniq("Tractor")
    cli("machine", "create", m, "--type", "tractor")
    cli("assign", "start", dev_name, m, "--from", "2026-11-01T00:00Z")
    listing = cli("assign", "list", "--device", dev_name).output
    aid = re.search(r"^([0-9a-f-]{36})", listing.splitlines()[1]).group(1)
    assert cli("assign", "delete", aid, input="n\n").exit_code != 0
    r = cli("assign", "delete", aid, input="y\n")
    assert r.exit_code == 0 and "Deleted" in r.output
    assert "No assignments" in cli("assign", "list", "--device", dev_name).output


# --- attribution (spec: point-to-machine attribution) ------------------------------


def test_attribution_follows_recorded_time(engine, new_device):
    dev, _ = new_device()
    with engine.begin() as conn:
        a = machines.create(conn, uniq("Tractor A"), "tractor", None)
        b = machines.create(conn, uniq("Tractor B"), "tractor", None)
        cut = datetime(2026, 12, 1, tzinfo=UTC)
        machines.assign(conn, dev.name, a.name, datetime(2026, 11, 1, tzinfo=UTC), cut)
        machines.assign(conn, dev.name, b.name, cut)
        assert machines.machine_at(conn, dev.id, datetime(2026, 11, 30, 23, 59, tzinfo=UTC)) == a.id
        assert machines.machine_at(conn, dev.id, cut) == b.id  # end exclusive, start inclusive
        assert machines.machine_at(conn, dev.id, datetime(2026, 10, 1, tzinfo=UTC)) is None


def test_get_machines_endpoint(client, admin_headers, engine):
    with engine.begin() as conn:
        m = machines.create(conn, uniq("Swaraj 855"), "tractor", 35)
    r = client.get("/api/machines", headers=admin_headers)
    assert r.status_code == 200
    item = next(x for x in r.json()["machines"] if x["id"] == str(m.id))
    assert item == {"id": str(m.id), "name": m.name, "type": "tractor", "max_speed_kmh": 35}
    assert client.get("/api/machines").status_code == 401
