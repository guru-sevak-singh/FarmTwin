# 3. Tracking core (built: change `backend-tracking-core`, archived 2026-12-13)

**In one sentence:** the backend reliably records *where each machine was, and when*,
even when the phone is offline for days and the server is asleep.

Specs: `openspec/specs/` (api-access, machine-registry, gps-ingestion, gps-quality,
track-history, live-feed). Code: `backend/src/farmtwin/`.

## 3.1 Uploading GPS points: `POST /api/device/points`

```mermaid
sequenceDiagram
    autonumber
    participant P as Phone
    participant API as Backend
    participant DB as Neon (PostGIS)
    participant Hub as Live feed hub
    participant D as Dashboard

    P->>API: batch of 1-500 points + device token
    API->>API: check token (device is taken from the token)
    API->>API: validate each point on its own<br/>(bad ones go to "rejected", the rest continue)
    API->>DB: lock this device (one upload at a time per phone)
    API->>DB: INSERT ... ON CONFLICT (id) DO NOTHING
    DB-->>API: IDs that were new
    API->>DB: for the others: same values? -> duplicate<br/>different values? -> conflict, payload saved in upload_conflict
    API->>DB: recompute quality flags around the new points
    API->>DB: COMMIT
    API-->>P: accepted / duplicates / conflicts / rejected / server_time
    API->>Hub: after commit only: new points + changed flags
    Hub-->>D: "points" and "flags_changed" messages
```

**Every point lands in exactly one list.** The phone may treat `accepted` and
`duplicates` as safely synced and delete its local copy. Re-sending a whole batch is
always safe.

```mermaid
flowchart TD
    In["A point arrives"] --> V{"Valid?<br/>UUID, lat/lon in range,<br/>time has a UTC offset,<br/>walk_id a UUID if present"}
    V -- no --> Rej["rejected<br/>(with reason)"]
    V -- yes --> New{"ID already stored?"}
    New -- no --> Acc["accepted<br/>stored exactly as sent"]
    New -- yes --> Same{"Same values?"}
    Same -- yes --> Dup["duplicate<br/>nothing changes"]
    Same -- no --> Con["conflict<br/>original kept,<br/>new payload logged"]
```

## 3.2 Quality flags: flag, never delete

Raw points are protected by a database trigger: no UPDATE or DELETE is possible. Flags
live in a separate table and are recomputed whenever data or settings change.

```mermaid
flowchart TD
    P["Point (in recorded_at order, per device)"] --> F{"recorded_at more than 300 s<br/>after server received it?"}
    F -- yes --> FT["future_timestamp"]
    P --> A{"accuracy_m?"}
    A -- missing --> AU["accuracy_unknown"]
    A -- "over 20 m" --> LA["low_accuracy"]
    A -- "20 m or less" --> J
    F -- no --> J{"Jump check:<br/>speed in AND speed out of a run<br/>of 1-5 points both over the limit?"}
    J -- "yes: it went and came back" --> IJ["impossible_jump"]
    J -- "no, or it never came back<br/>(real relocation)" --> Clean["clean"]
```

How the jump check measures speed (all thresholds are settings, changeable with
`farmtwin-admin settings set`):

```mermaid
flowchart LR
    D["distance between two points<br/>(on the WGS84 ellipsoid)"] --> M["minus both points' accuracy<br/>(never below 0)"]
    M --> S["divide by time apart = implied speed"]
    S --> L{"over the limit?"}
    L --> L1["limit, chosen by the later point:<br/>walk speed limit (15 km/h) if it has a walk_id,<br/>else the machine's max speed at that time,<br/>else default 40 km/h"]
```

A single spike, and a real move, side by side:

```mermaid
flowchart LR
    subgraph Spike["Spike: flagged"]
        A1((A)) -- "300 m in 5 s" --> B1((B))
        B1 -- "300 m back in 5 s" --> C1((C))
    end
    subgraph Move["Real move after 2 h off: not flagged"]
        A2((A)) -- "5 km" --> B2((B))
        B2 -- "10 m" --> C2((C))
    end
```

**Same flags whatever the arrival order:** flags depend only on the points sorted by
time, so syncing a week of points in shuffled batches gives the same result as
uploading them live.

## 3.3 Reading history and the live feed (admin token)

```mermaid
flowchart LR
    Dash["Dashboard / any client<br/>with the admin token"]
    Dash -- "GET /api/history/points<br/>device_id or machine_id,<br/>from, to (max 31 days),<br/>clean=true|false, cursor" --> H["Track ordered by recorded_at<br/>raw = every point<br/>clean = flagged points left out"]
    Dash -- "GET /api/latest" --> L["Latest clean position<br/>per device"]
    Dash -- "GET /api/devices<br/>GET /api/machines" --> R["Devices, machines,<br/>assignments"]
    Dash -- "WS /api/live" --> W["Live messages"]
```

```mermaid
sequenceDiagram
    participant D as Dashboard
    participant API as Backend
    participant Admin as farmtwin-admin (your PC)
    D->>API: open WebSocket /api/live
    D->>API: {"type": "auth", "token": admin token}
    API-->>D: {"type": "ready"}
    loop while connected
        API-->>D: {"type": "points", ...} after each upload
        API-->>D: {"type": "ping"} every 30 s
    end
    Admin->>API: changes settings -> flags recomputed in the DB<br/>(arrives via PostgreSQL LISTEN/NOTIFY)
    API-->>D: {"type": "flags_changed", ...}
    Note over D,API: Missed messages (server asleep, restart)<br/>are caught up through history and /api/latest
```

## 3.4 Who can call what

```mermaid
flowchart LR
    DT["Device token ftd_...<br/>one per phone,<br/>shown once, stored hashed"] --> DE["/api/device/*<br/>upload points"]
    DT --> ME["GET /api/device/me<br/>check the token, get server time<br/><i>PLANNED: change 3</i>"]
    AT["Admin token fta_...<br/>one, only its hash is<br/>on the server"] --> AE["everything else:<br/>history, latest, devices,<br/>machines, live feed"]
    CLI["farmtwin-admin<br/>(your PC, DB connection)"] --> M["register / revoke devices,<br/>machines, assignments,<br/>settings, new admin token"]
    DT -. "refused" .-> AE
    AT -. "refused" .-> DE
```

`GET /api/device/me` is **planned** in change `android-tracking-app`: it confirms a device
token and returns the device's ID, name and the server time, and stores nothing. Any kind
of device can use it, not only phones.

## 3.5 Data model

```mermaid
erDiagram
    device ||--o{ gps_point : records
    device ||--o{ assignment : "attached via"
    machine ||--o{ assignment : "attached via"
    gps_point ||--|| point_quality : "flags (recomputable)"
    device ||--o{ upload_conflict : "rejected re-sends"

    device {
        uuid id PK
        text name
        text token_sha256 "hash only"
        text status "active / revoked"
    }
    machine {
        uuid id PK
        text name
        text type
        float max_speed_kmh "used by jump check"
    }
    assignment {
        uuid id PK
        uuid device_id FK
        uuid machine_id FK
        tstzrange valid "which phone was on which machine, when"
    }
    gps_point {
        uuid id PK "made by the phone"
        uuid device_id FK
        timestamptz recorded_at "phone time, UTC"
        timestamptz received_at "server time"
        float lat
        float lon
        float accuracy_m
        jsonb raw "exactly as received"
        uuid walk_id "boundary walk, optional"
        geography geog "PostGIS point"
    }
    point_quality {
        uuid point_id PK
        text_array flags "text[] in PostgreSQL"
    }
    upload_conflict {
        bigint id PK
        uuid point_id
        jsonb payload
    }
    settings {
        float accuracy_threshold_m "20"
        float default_speed_limit_kmh "40"
        int max_spike_run "5"
        float future_tolerance_s "300"
        float walk_speed_limit_kmh "15"
        float section_tolerance_m "0.5"
        float bigha_m2 "not set"
    }
```

`gps_point` has a trigger that refuses every UPDATE and DELETE. Points recorded during
a boundary walk carry a `walk_id`; the walk and the farm-planning tables are in
[diagram 4](04-farm-planning.md#48-data-model).
