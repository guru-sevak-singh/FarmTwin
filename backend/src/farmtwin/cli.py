"""farmtwin-admin: the admin command-line tool (design D11).

Runs on your PC and talks straight to the database in DATABASE_URL (from the
environment or backend/.env). Use --env-file to point at another file, for example
`--env-file .env.production`.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError

from farmtwin.config import Settings
from farmtwin.db.engine import make_engine
from farmtwin.security import ADMIN_PREFIX, hash_token, new_token
from farmtwin.services import devices, machines, quality

app = typer.Typer(
    help="FarmTwin admin commands. Runs against the database in DATABASE_URL.",
    no_args_is_help=True,
)
device_app = typer.Typer(help="Register, list, revoke devices and rotate their tokens.")
admin_token_app = typer.Typer(help="Create the shared admin token for the dashboard.")
app.add_typer(device_app, name="device", no_args_is_help=True)
machine_app = typer.Typer(help="Create and list machines (tractor, cultivator, ...).")
assign_app = typer.Typer(help="Which device rides on which machine, and when.")
app.add_typer(admin_token_app, name="admin-token", no_args_is_help=True)
app.add_typer(machine_app, name="machine", no_args_is_help=True)
app.add_typer(assign_app, name="assign", no_args_is_help=True)
settings_app = typer.Typer(help="Quality thresholds, history and farm-planning settings.")
app.add_typer(settings_app, name="settings", no_args_is_help=True)


@app.callback()
def _root(
    ctx: typer.Context,
    env_file: Annotated[
        Path | None,
        typer.Option(help="Read settings from this file instead of backend/.env."),
    ] = None,
) -> None:
    ctx.ensure_object(dict)
    ctx.obj.setdefault("env_file", env_file)


def _engine(ctx: typer.Context) -> Engine:
    """Tests inject an engine via `obj={"engine": ...}`; otherwise use DATABASE_URL."""
    if "engine" not in ctx.obj:
        env_file = ctx.obj.get("env_file")
        settings = Settings(_env_file=env_file) if env_file else Settings()
        ctx.obj["engine"] = make_engine(settings.sqlalchemy_url())
    return ctx.obj["engine"]


def _fail(message: str) -> None:
    typer.secho(f"Error: {message}", fg=typer.colors.RED, err=True)
    raise typer.Exit(1)


def _fmt_time(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%SZ") if value else "-"


def _show_token(token: str, what: str) -> None:
    typer.echo("")
    typer.secho(f"  {what}: {token}", bold=True)
    typer.secho(
        "  Copy it now: it is shown only this once and cannot be retrieved later.",
        fg=typer.colors.YELLOW,
    )


# --- devices -----------------------------------------------------------------------


@device_app.command("register")
def device_register(
    ctx: typer.Context, name: Annotated[str, typer.Argument(help="e.g. 'Moto G45'")]
) -> None:
    """Register a new device and print its token once."""
    try:
        with _engine(ctx).begin() as conn:
            dev, token = devices.register(conn, name)
    except devices.DeviceError as e:
        _fail(str(e))
    typer.echo(f"Registered device {dev.name!r}")
    typer.echo(f"  Device ID: {dev.id}")
    _show_token(token, "Device token")


@device_app.command("list")
def device_list(ctx: typer.Context) -> None:
    """List devices (tokens are never shown)."""
    with _engine(ctx).connect() as conn:
        rows = devices.list_all(conn)
    if not rows:
        typer.echo("No devices registered.")
        return
    typer.echo(f"{'ID':36}  {'NAME':24}  {'STATUS':8}  {'CREATED (UTC)':20}  REVOKED (UTC)")
    for d in rows:
        typer.echo(
            f"{d.id!s:36}  {d.name:24.24}  {d.status:8}  "
            f"{_fmt_time(d.created_at):20}  {_fmt_time(d.revoked_at)}"
        )


@device_app.command("revoke")
def device_revoke(
    ctx: typer.Context,
    device: Annotated[str, typer.Argument(help="Device ID or name")],
    yes: Annotated[bool, typer.Option("--yes", help="Skip the confirmation question")] = False,
) -> None:
    """Revoke a device: its token stops working at once. Its points are kept."""
    if not yes:
        typer.confirm(f"Revoke device {device!r}? It cannot be re-activated", abort=True)
    try:
        with _engine(ctx).begin() as conn:
            dev = devices.revoke(conn, device)
    except devices.DeviceError as e:
        _fail(str(e))
    typer.echo(f"Revoked device {dev.name!r} ({dev.id}). Its stored points are kept.")


@device_app.command("rotate")
def device_rotate(
    ctx: typer.Context, device: Annotated[str, typer.Argument(help="Device ID or name")]
) -> None:
    """Give a device a new token; the old one stops working at once."""
    try:
        with _engine(ctx).begin() as conn:
            dev, token = devices.rotate(conn, device)
    except devices.DeviceError as e:
        _fail(str(e))
    typer.echo(f"New token for device {dev.name!r} ({dev.id}). The old token no longer works.")
    _show_token(token, "Device token")


# --- admin token -------------------------------------------------------------------


@admin_token_app.command("new")
def admin_token_new() -> None:
    """Create a new admin token and print it with the hash to configure.

    Nothing is stored in the database: put the hash in FARMTWIN_ADMIN_TOKEN_SHA256
    (backend/.env locally, the Render environment in production)."""
    token = new_token(ADMIN_PREFIX)
    _show_token(token, "Admin token")
    typer.echo("")
    typer.echo("  Put this line in backend/.env (and in Render's environment settings):")
    typer.secho(f"  FARMTWIN_ADMIN_TOKEN_SHA256={hash_token(token)}", bold=True)
    typer.echo("  Restart the server afterwards. Any previous admin token stops working.")


# --- machines ----------------------------------------------------------------------


def _parse_time(value: str) -> datetime:
    """`now`, or ISO-8601 with an offset, e.g. 2026-11-01T05:30:00+05:30 or ...Z."""
    if value.strip().lower() == "now":
        return datetime.now(UTC)
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        raise typer.BadParameter(
            f"{value!r} is not a date-time like 2026-11-01T05:30+05:30"
        ) from None
    if dt.utcoffset() is None:
        raise typer.BadParameter(
            f"{value!r} has no UTC offset. Add one, e.g. +05:30 for India or Z for UTC"
        )
    return dt


def _speed(value: float | None) -> str:
    return f"{value:g} km/h" if value is not None else "default"


@machine_app.command("create")
def machine_create(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="Unique name, e.g. 'Swaraj 855'")],
    type_: Annotated[str, typer.Option("--type", help="tractor, cultivator, harvester, other...")],
    max_speed: Annotated[
        float | None, typer.Option(help="Max speed in km/h (used to flag GPS jumps)")
    ] = None,
) -> None:
    """Create a machine."""
    try:
        with _engine(ctx).begin() as conn:
            m = machines.create(conn, name, type_, max_speed)
    except machines.MachineError as e:
        _fail(str(e))
    typer.echo(f"Created machine {m.name!r} ({m.type}, max speed {_speed(m.max_speed_kmh)})")
    typer.echo(f"  Machine ID: {m.id}")


@machine_app.command("list")
def machine_list(ctx: typer.Context) -> None:
    """List machines."""
    with _engine(ctx).connect() as conn:
        rows = machines.list_all(conn)
    if not rows:
        typer.echo("No machines.")
        return
    typer.echo(f"{'ID':36}  {'NAME':24}  {'TYPE':12}  MAX SPEED")
    for m in rows:
        typer.echo(f"{m.id!s:36}  {m.name:24.24}  {m.type:12.12}  {_speed(m.max_speed_kmh)}")


@machine_app.command("set-max-speed")
def machine_set_max_speed(
    ctx: typer.Context,
    machine: Annotated[str, typer.Argument(help="Machine ID or name")],
    km_h: Annotated[
        float | None, typer.Argument(help="New max speed in km/h; omit to use the default")
    ] = None,
) -> None:
    """Change a machine's max speed (quality flags are recomputed)."""
    try:
        with _engine(ctx).begin() as conn:
            m = machines.set_max_speed(conn, machine, km_h)
            _after_quality_inputs_changed(conn, machines.devices_ever_on(conn, m.id))
    except machines.MachineError as e:
        _fail(str(e))
    typer.echo(f"Machine {m.name!r} max speed is now {_speed(m.max_speed_kmh)}")


# --- assignments -------------------------------------------------------------------


@assign_app.command("start")
def assign_start(
    ctx: typer.Context,
    device: Annotated[str, typer.Argument(help="Device ID or name")],
    machine: Annotated[str, typer.Argument(help="Machine ID or name")],
    from_: Annotated[
        str, typer.Option("--from", help="Start: 'now' or e.g. 2026-11-01T06:00+05:30")
    ] = "now",
    until: Annotated[str | None, typer.Option(help="Optional end (exclusive)")] = None,
) -> None:
    """Put a device on a machine from a start time (may be in the past)."""
    start = _parse_time(from_)
    end = _parse_time(until) if until else None
    try:
        with _engine(ctx).begin() as conn:
            a = machines.assign(conn, device, machine, start, end)
            _after_quality_inputs_changed(conn, [a.device_id])
    except machines.MachineError as e:
        _fail(str(e))
    typer.echo(f"Created {a.describe()}")


@assign_app.command("end")
def assign_end(
    ctx: typer.Context,
    device: Annotated[str, typer.Argument(help="Device ID or name")],
    at: Annotated[str, typer.Option(help="End (exclusive): 'now' or a time with offset")] = "now",
) -> None:
    """End a device's open assignment. The assignment stays in the history."""
    try:
        with _engine(ctx).begin() as conn:
            a = machines.end_open(conn, device, _parse_time(at))
            _after_quality_inputs_changed(conn, [a.device_id])
    except machines.MachineError as e:
        _fail(str(e))
    typer.echo(f"Ended {a.describe()}")


@assign_app.command("list")
def assign_list(
    ctx: typer.Context,
    device: Annotated[str | None, typer.Option(help="Only this device (ID or name)")] = None,
) -> None:
    """Show the assignment history, oldest first (times in UTC)."""
    try:
        with _engine(ctx).connect() as conn:
            rows = machines.list_assignments(conn, device)
    except machines.MachineError as e:
        _fail(str(e))
    if not rows:
        typer.echo("No assignments.")
        return
    typer.echo(f"{'ID':36}  {'DEVICE':20}  {'MACHINE':20}  {'FROM (UTC)':20}  UNTIL (UTC)")
    for a in rows:
        typer.echo(
            f"{a.id!s:36}  {a.device_name:20.20}  {a.machine_name:20.20}  "
            f"{_fmt_time(a.start):20}  {_fmt_time(a.end) if a.end else 'open'}"
        )


@assign_app.command("delete")
def assign_delete(
    ctx: typer.Context,
    assignment_id: Annotated[uuid.UUID, typer.Argument(help="Assignment ID (see assign list)")],
    yes: Annotated[bool, typer.Option("--yes", help="Skip the confirmation question")] = False,
) -> None:
    """Delete an assignment entered by mistake. GPS points are not touched; they are
    simply attributed by the remaining assignments."""
    try:
        with _engine(ctx).connect() as conn:
            a = machines._get(conn, assignment_id)
        if not yes:
            typer.confirm(f"Delete {a.describe()}?", abort=True)
        with _engine(ctx).begin() as conn:
            machines.delete(conn, assignment_id)
            _after_quality_inputs_changed(conn, [a.device_id])
    except machines.MachineError as e:
        _fail(str(e))
    typer.echo(f"Deleted {a.describe()}")


def _after_quality_inputs_changed(conn, device_ids=None) -> None:
    """Machine speeds, assignments and settings feed the quality checks: recompute
    the affected devices' flags (all if None) and tell running servers what changed
    (delivered after commit)."""
    changes = quality.recompute_devices(conn, device_ids)
    quality.notify_changes(conn, changes)
    if changes:
        typer.echo(f"Quality flags recomputed: {len(changes)} point(s) changed.")


# --- settings ----------------------------------------------------------------------

_SETTING_HELP = {
    "accuracy_threshold_m": "Flag points less accurate than this (metres)",
    "default_speed_limit_kmh": "Speed limit when no machine max speed applies (km/h)",
    "max_spike_run": "Longest run of points flagged as one GPS jump (N)",
    "future_tolerance_s": "Allowed clock lead before flagging a future timestamp (s)",
    "segment_gap_s": "Gap that starts a new track segment in history (s)",
    "backfill_threshold_s": "Age after which live points are marked backfill (s)",
    "walk_speed_limit_kmh": "Speed limit for boundary-walk points (km/h)",
    "section_tolerance_m": "Widest allowed section overlap / outside-farm strip (m)",
    "bigha_m2": "Size of one bigha in m2 (not set = bigha not shown)",
}


@settings_app.command("show")
def settings_show(ctx: typer.Context) -> None:
    """Show the quality, history and farm-planning settings."""
    with _engine(ctx).connect() as conn:
        s = quality.load_settings(conn)
    values = {
        "accuracy_threshold_m": s.quality.accuracy_threshold_m,
        "default_speed_limit_kmh": s.quality.default_speed_limit_kmh,
        "max_spike_run": s.quality.max_spike_run,
        "future_tolerance_s": s.quality.future_tolerance_s,
        "segment_gap_s": s.segment_gap_s,
        "backfill_threshold_s": s.backfill_threshold_s,
        "walk_speed_limit_kmh": s.walk_speed_limit_kmh,
        "section_tolerance_m": s.section_tolerance_m,
        "bigha_m2": s.bigha_m2,
    }
    for name, value in values.items():
        shown = "not set" if value is None else f"{value:g}"
        typer.echo(f"{name:24} {shown:<8}  {_SETTING_HELP[name]}")


@settings_app.command("set")
def settings_set(
    ctx: typer.Context,
    accuracy_threshold_m: Annotated[float | None, typer.Option()] = None,
    default_speed_limit_kmh: Annotated[float | None, typer.Option()] = None,
    max_spike_run: Annotated[int | None, typer.Option()] = None,
    future_tolerance_s: Annotated[float | None, typer.Option()] = None,
    segment_gap_s: Annotated[float | None, typer.Option()] = None,
    backfill_threshold_s: Annotated[float | None, typer.Option()] = None,
    walk_speed_limit_kmh: Annotated[
        float | None, typer.Option(help="Speed limit for boundary-walk points (km/h)")
    ] = None,
    section_tolerance_m: Annotated[
        float | None,
        typer.Option(help="Widest allowed section overlap or outside-farm strip (m)"),
    ] = None,
    bigha_m2: Annotated[
        float | None, typer.Option(help="Size of one bigha in m2 (local; e.g. 2529.29)")
    ] = None,
    unset_bigha: Annotated[
        bool, typer.Option("--unset-bigha", help="Stop showing areas in bigha")
    ] = False,
) -> None:
    """Change settings. Quality changes recompute flags; raw points are never changed."""
    if unset_bigha and bigha_m2 is not None:
        _fail("Give either --bigha-m2 or --unset-bigha, not both")
    values = {
        k: v
        for k, v in {
            "accuracy_threshold_m": accuracy_threshold_m,
            "default_speed_limit_kmh": default_speed_limit_kmh,
            "max_spike_run": max_spike_run,
            "future_tolerance_s": future_tolerance_s,
            "segment_gap_s": segment_gap_s,
            "backfill_threshold_s": backfill_threshold_s,
            "walk_speed_limit_kmh": walk_speed_limit_kmh,
            "section_tolerance_m": section_tolerance_m,
            "bigha_m2": bigha_m2,
        }.items()
        if v is not None
    }
    if unset_bigha:
        values["bigha_m2"] = None
    if not values:
        _fail("Give at least one setting to change (see --help)")
    try:
        with _engine(ctx).begin() as conn:
            _, recompute = quality.update_settings(conn, **values)
            if recompute:
                _after_quality_inputs_changed(conn)
    except IntegrityError:
        _fail(
            "Value out of range (thresholds and tolerances must be >= 0; "
            "speeds, N and the bigha size must be > 0)"
        )
    typer.echo("Settings updated:")
    ctx.invoke(settings_show, ctx)
