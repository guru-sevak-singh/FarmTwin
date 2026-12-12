"""Machines and time-ranged device assignments (spec machine-registry).

An assignment covers [start, end): start inclusive, end exclusive; no end = open.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from farmtwin.services import devices


class MachineError(Exception):
    pass


@dataclass(frozen=True)
class Machine:
    id: uuid.UUID
    name: str
    type: str
    max_speed_kmh: float | None
    created_at: datetime


@dataclass(frozen=True)
class Assignment:
    id: uuid.UUID
    device_id: uuid.UUID
    device_name: str
    machine_id: uuid.UUID
    machine_name: str
    start: datetime
    end: datetime | None

    def describe(self) -> str:
        end = self.end.isoformat() if self.end else "open"
        return (
            f"assignment {self.id}: {self.device_name!r} on {self.machine_name!r} "
            f"from {self.start.isoformat()} to {end}"
        )


_M_COLS = "id, name, type, max_speed_kmh, created_at"
_A_SELECT = """
    SELECT a.id, a.device_id, d.name, a.machine_id, m.name, lower(a.valid), upper(a.valid)
    FROM assignment a JOIN device d ON d.id = a.device_id JOIN machine m ON m.id = a.machine_id
"""


# --- machines ----------------------------------------------------------------------


def create(conn: Connection, name: str, type_: str, max_speed_kmh: float | None) -> Machine:
    name, type_ = name.strip(), type_.strip()
    if not name or not type_:
        raise MachineError("Machine name and type must not be empty")
    if max_speed_kmh is not None and max_speed_kmh <= 0:
        raise MachineError("Max speed must be greater than 0 km/h")
    if conn.execute(text("SELECT 1 FROM machine WHERE name = :n"), {"n": name}).first():
        raise MachineError(f"A machine named {name!r} already exists")
    row = conn.execute(
        text(
            "INSERT INTO machine (name, type, max_speed_kmh) VALUES (:n, :t, :s) "
            f"RETURNING {_M_COLS}"
        ),
        {"n": name, "t": type_, "s": max_speed_kmh},
    ).one()
    return Machine(*row)


def list_all(conn: Connection) -> list[Machine]:
    return [Machine(*r) for r in conn.execute(text(f"SELECT {_M_COLS} FROM machine ORDER BY name"))]


def find(conn: Connection, ref: str) -> Machine:
    try:
        row = conn.execute(
            text(f"SELECT {_M_COLS} FROM machine WHERE id = :id"), {"id": uuid.UUID(ref)}
        ).first()
    except ValueError:
        row = conn.execute(
            text(f"SELECT {_M_COLS} FROM machine WHERE name = :n"), {"n": ref}
        ).first()
    if row is None:
        raise MachineError(f"No machine {ref!r}")
    return Machine(*row)


def set_max_speed(conn: Connection, ref: str, max_speed_kmh: float | None) -> Machine:
    if max_speed_kmh is not None and max_speed_kmh <= 0:
        raise MachineError("Max speed must be greater than 0 km/h")
    m = find(conn, ref)
    row = conn.execute(
        text(f"UPDATE machine SET max_speed_kmh = :s WHERE id = :id RETURNING {_M_COLS}"),
        {"id": m.id, "s": max_speed_kmh},
    ).one()
    return Machine(*row)


# --- assignments -------------------------------------------------------------------


def _device(conn: Connection, ref: str):
    try:
        return devices.find(conn, ref)
    except devices.DeviceError as e:
        raise MachineError(str(e)) from None


def list_assignments(conn: Connection, device_ref: str | None = None) -> list[Assignment]:
    sql, params = _A_SELECT, {}
    if device_ref:
        sql += " WHERE a.device_id = :d"
        params["d"] = _device(conn, device_ref).id
    sql += " ORDER BY lower(a.valid), d.name"
    return [Assignment(*r) for r in conn.execute(text(sql), params)]


def _overlapping(conn: Connection, column: str, value: uuid.UUID, start, end, exclude=None):
    sql = (
        _A_SELECT
        + f" WHERE a.{column} = :v AND a.valid && tstzrange(:s, :e, '[)')"
        + (" AND a.id <> :x" if exclude else "")
        + " ORDER BY lower(a.valid)"
    )
    return [
        Assignment(*r)
        for r in conn.execute(text(sql), {"v": value, "s": start, "e": end, "x": exclude})
    ]


def assign(
    conn: Connection,
    device_ref: str,
    machine_ref: str,
    start: datetime,
    end: datetime | None = None,
) -> Assignment:
    _require_aware(start, end)
    if end is not None and end <= start:
        raise MachineError("The end must be after the start")
    dev = _device(conn, device_ref)
    mach = find(conn, machine_ref)
    for column, value, what in (
        ("device_id", dev.id, "device"),
        ("machine_id", mach.id, "machine"),
    ):
        clash = _overlapping(conn, column, value, start, end)
        if clash:
            hint = " End it first with `assign end`." if clash[0].end is None else ""
            raise MachineError(f"Overlaps the {what}'s existing {clash[0].describe()}.{hint}")
    new_id = conn.execute(
        text(
            "INSERT INTO assignment (device_id, machine_id, valid) "
            "VALUES (:d, :m, tstzrange(:s, :e, '[)')) RETURNING id"
        ),
        {"d": dev.id, "m": mach.id, "s": start, "e": end},
    ).scalar_one()
    return _get(conn, new_id)


def end_open(conn: Connection, device_ref: str, at: datetime) -> Assignment:
    """End the device's open assignment at `at` (exclusive)."""
    _require_aware(at)
    dev = _device(conn, device_ref)
    row = conn.execute(
        text("SELECT id, lower(valid) FROM assignment WHERE device_id = :d AND upper_inf(valid)"),
        {"d": dev.id},
    ).first()
    if row is None:
        raise MachineError(f"Device {dev.name!r} has no open assignment")
    if at <= row[1]:
        raise MachineError(f"The end must be after the assignment's start ({row[1].isoformat()})")
    conn.execute(
        text("UPDATE assignment SET valid = tstzrange(lower(valid), :e, '[)') WHERE id = :id"),
        {"id": row[0], "e": at},
    )
    return _get(conn, row[0])


def delete(conn: Connection, assignment_id: uuid.UUID) -> Assignment:
    a = _get(conn, assignment_id)
    conn.execute(text("DELETE FROM assignment WHERE id = :id"), {"id": assignment_id})
    return a


def _get(conn: Connection, assignment_id: uuid.UUID) -> Assignment:
    row = conn.execute(text(_A_SELECT + " WHERE a.id = :id"), {"id": assignment_id}).first()
    if row is None:
        raise MachineError(f"No assignment {assignment_id}")
    return Assignment(*row)


def machine_at(conn: Connection, device_id: uuid.UUID, at: datetime) -> uuid.UUID | None:
    """The machine `device_id` was assigned to at `at` (start inclusive, end exclusive)."""
    return conn.execute(
        text(
            "SELECT machine_id FROM assignment "
            "WHERE device_id = :d AND valid @> CAST(:t AS timestamptz)"
        ),
        {"d": device_id, "t": at},
    ).scalar()


def _require_aware(*values: datetime | None) -> None:
    for v in values:
        if v is not None and v.utcoffset() is None:
            raise MachineError("Times must include a UTC offset, e.g. 2026-11-01T05:30:00+05:30")


def devices_ever_on(conn: Connection, machine_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        conn.execute(
            text("SELECT DISTINCT device_id FROM assignment WHERE machine_id = :m"),
            {"m": machine_id},
        ).scalars()
    )
