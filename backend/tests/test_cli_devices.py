import re
import uuid

import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from farmtwin.cli import app
from farmtwin.security import hash_token

runner = CliRunner()
TOKEN_RE = re.compile(r"Device token: (ftd_[A-Za-z0-9_-]{43})")


@pytest.fixture
def cli(engine):
    def invoke(*args, input=None):
        return runner.invoke(app, list(args), obj={"engine": engine}, input=input)

    return invoke


def unique(name="Moto G45"):
    return f"{name} {uuid.uuid4().hex[:6]}"


def test_register_prints_token_once_and_stores_only_hash(cli, engine):
    name = unique()
    result = cli("device", "register", name)
    assert result.exit_code == 0, result.output
    token = TOKEN_RE.search(result.output).group(1)
    assert "shown only this once" in result.output
    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT token_sha256 FROM device WHERE name = :n"), {"n": name}
        ).scalar_one()
        dump = conn.execute(text("SELECT string_agg(device::text, '') FROM device")).scalar_one()
    assert stored == hash_token(token)
    assert token not in dump


def test_list_shows_no_tokens(cli):
    name = unique()
    token = TOKEN_RE.search(cli("device", "register", name).output).group(1)
    result = cli("device", "list")
    assert result.exit_code == 0
    assert name in result.output and "active" in result.output
    assert token not in result.output and "ftd_" not in result.output


def test_duplicate_name_rejected(cli):
    name = unique()
    cli("device", "register", name)
    result = cli("device", "register", name)
    assert result.exit_code == 1 and "already exists" in result.output


def test_revoke_requires_confirmation(cli):
    name = unique()
    cli("device", "register", name)
    assert cli("device", "revoke", name, input="n\n").exit_code != 0
    result = cli("device", "revoke", name, input="y\n")
    assert result.exit_code == 0 and "kept" in result.output
    assert "revoked" in cli("device", "list").output


def test_rotate_gives_new_token(cli):
    name = unique()
    old = TOKEN_RE.search(cli("device", "register", name).output).group(1)
    result = cli("device", "rotate", name)
    assert result.exit_code == 0
    new = TOKEN_RE.search(result.output).group(1)
    assert new != old


def test_rotate_revoked_device_refused(cli):
    name = unique()
    cli("device", "register", name)
    cli("device", "revoke", name, "--yes")
    result = cli("device", "rotate", name)
    assert result.exit_code == 1 and "revoked" in result.output


def test_unknown_device(cli):
    result = cli("device", "revoke", "no-such-device", "--yes")
    assert result.exit_code == 1 and "No device" in result.output


def test_admin_token_new_prints_matching_hash():
    result = runner.invoke(app, ["admin-token", "new"])
    assert result.exit_code == 0
    token = re.search(r"Admin token: (fta_\S+)", result.output).group(1)
    digest = re.search(r"FARMTWIN_ADMIN_TOKEN_SHA256=([0-9a-f]{64})", result.output).group(1)
    assert hash_token(token) == digest
