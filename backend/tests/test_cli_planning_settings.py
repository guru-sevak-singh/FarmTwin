"""Task 1.2: farm-planning settings in `farmtwin-admin settings`."""

import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from farmtwin.cli import app

runner = CliRunner()


@pytest.fixture
def cli(engine):
    def invoke(*args):
        return runner.invoke(app, list(args), obj={"engine": engine})

    return invoke


@pytest.fixture
def restore_settings(engine):
    """Settings are one shared row: put the planning ones back afterwards."""
    with engine.connect() as conn:
        before = (
            conn.execute(
                text("SELECT section_tolerance_m, walk_speed_limit_kmh, bigha_m2 FROM settings")
            )
            .mappings()
            .one()
        )
    yield
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE settings SET section_tolerance_m = :section_tolerance_m, "
                "walk_speed_limit_kmh = :walk_speed_limit_kmh, bigha_m2 = :bigha_m2"
            ),
            dict(before),
        )


def _line(output: str, name: str) -> str:
    return next(line for line in output.splitlines() if line.startswith(name))


def test_show_lists_planning_settings(cli):
    out = cli("settings", "show").output
    assert "section_tolerance_m" in out
    assert "walk_speed_limit_kmh" in out
    assert "bigha_m2" in out


def test_set_and_unset_planning_settings(cli, restore_settings):
    r = cli(
        "settings",
        "set",
        "--section-tolerance-m",
        "1.5",
        "--walk-speed-limit-kmh",
        "12",
        "--bigha-m2",
        "2529.29",
    )
    assert r.exit_code == 0, r.output
    assert _line(r.output, "section_tolerance_m").split()[1] == "1.5"
    assert _line(r.output, "walk_speed_limit_kmh").split()[1] == "12"
    assert _line(r.output, "bigha_m2").split()[1] == "2529.29"

    r = cli("settings", "set", "--unset-bigha")
    assert r.exit_code == 0, r.output
    assert "not set" in _line(cli("settings", "show").output, "bigha_m2")


@pytest.mark.parametrize(
    "args",
    [
        ["--section-tolerance-m", "-1"],
        ["--walk-speed-limit-kmh", "0"],
        ["--bigha-m2", "0"],
    ],
)
def test_out_of_range_rejected(cli, restore_settings, args):
    r = cli("settings", "set", *args)
    assert r.exit_code == 1 and "out of range" in r.output


def test_bigha_and_unset_together_refused(cli):
    r = cli("settings", "set", "--bigha-m2", "2500", "--unset-bigha")
    assert r.exit_code == 1 and "not both" in r.output
