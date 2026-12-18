# 1. System overview

**Phase 1 idea:** an Android phone plays the "tractor". It records GPS points, keeps
them safe offline, and sends them to the backend. A 3D web dashboard shows where the
machines are and where they've been, on top of the farm's walked boundary.

## The parts

```mermaid
flowchart TB
    subgraph Field["In the field"]
        Phone["Android phone<br/>(acts as the tractor)<br/>Kotlin + Compose<br/><i>PLANNED: changes 3 and 4</i>"]
        Store[("Phone's local store<br/>every point saved here first")]
        Phone --> Store
    end

    subgraph Cloud["Cloud (free tiers)"]
        API["FastAPI backend<br/>on Render<br/><b>LIVE</b>"]
        DB[("PostgreSQL + PostGIS<br/>on Neon<br/><b>LIVE</b>")]
        API <--> DB
    end

    subgraph Office["At home / office"]
        Dash["3D dashboard<br/>React + three.js<br/><i>PLANNED: change 5</i>"]
        Admin["farmtwin-admin<br/>command-line tool<br/>on your PC<br/><b>LIVE</b>"]
    end

    Store -- "batches of points, walk finishes<br/>(device token, safe to retry)" --> API
    Store -- "planning edits, queued offline<br/>(admin token, safe to retry)" --> API
    API -- "history, live feed, farm plans<br/>(admin token)" --> Dash
    Admin -- "devices, machines,<br/>settings incl. tolerance and bigha<br/>(direct DB)" --> DB
```

How the phone works inside (planned): see [5. Android app: tracking and sync](05-android-app.md)
and [6. Android app: walks and planning](06-android-walks-planning.md).

## Why it's shaped like this

```mermaid
flowchart TD
    A["Render free tier sleeps when idle<br/>and wakes slowly"] --> B["Phone must work offline<br/>and sync later"]
    B --> C["Every point gets its own ID on the phone"]
    C --> D["Server ignores points it already has<br/>so retries never duplicate"]
    E["Accuracy matters most"] --> F["Raw points are never changed or deleted"]
    F --> G["Bad points are flagged, not removed<br/>(flags can be recomputed any time)"]
    H["Free and open-source only"] --> I["PostGIS, OpenStreetMap,<br/>three.js, no Google Maps"]
```

## Build order (Phase 1)

```mermaid
flowchart LR
    C1["1. backend-tracking-core<br/><b>DONE, live</b>"] --> C2["2. backend-farm-planning<br/><b>DONE, live</b>"]
    C2 --> C3["3. android-tracking-app<br/>tracking and sync<br/><i>proposed, see diagram 5</i>"]
    C3 --> C4["4. android-walks-planning<br/>walks, map, planning<br/><i>proposed, see diagram 6</i>"]
    C4 --> C5["5. dashboard-3d<br/><i>planned</i>"]
```
