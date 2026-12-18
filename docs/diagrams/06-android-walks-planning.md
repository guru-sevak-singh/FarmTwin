# 6. Android app: walks and planning (change `android-walks-planning`)

> **BUILT, being tested.** Everything here is built and checked against the backend on the
> PC; the phone checks and the field test are still to do. This shows the design in
> `openspec/changes/android-walks-planning/`. It builds on
> [5. Android app: tracking and sync](05-android-app.md). When the change is archived,
> this banner goes and the diagrams are checked against the code.

**In one sentence:** the farmer walks boundaries and plans the season on the phone, even
with no signal; every walk and every edit waits safely on the phone until the server
takes it.

Specs: `openspec/changes/android-walks-planning/specs/` (phone-boundary-walk,
phone-planning). Code: `android/`. No backend changes.

## 6.1 What this change adds to the phone

```mermaid
flowchart TB
    Svc["Recording service<br/>(from change 3)"]
    UI["New screens<br/>Walk, Walks, Walk result, Farm,<br/>Plans, Plan, Section, Queue"]
    Map["Map<br/>MapLibre + OpenStreetMap tiles<br/>(shapes still draw offline)"]

    subgraph DB["On-phone database"]
        Pts[("points<br/>(from change 3; walk points<br/>carry a walk_id)")]
        Walks[("walks<br/>active, waiting, finished,<br/>refused, failed, abandoned")]
        Out[("planning queue<br/>edits with client UUIDs")]
        Cache[("cache<br/>last farm, plans, sections<br/>read from the server")]
    end

    Sync["Sync engine, one run at a time:<br/>1 points (change 3)<br/>2 walk finishes, 3 planning queue,<br/>4 refresh cache (this change)"]
    API["FarmTwin backend"]

    UI -- "start / finish walk" --> Walks
    Walks -- "tag new points" --> Svc
    Svc --> Pts
    UI -- "planning edits" --> Out
    Cache --> UI
    Map --> UI
    Pts --> Sync
    Walks --> Sync
    Out --> Sync
    Sync <--> API
    Sync --> Cache
```

A step that is blocked (no device token, a rejected token, uploads paused) holds only its
own work: the later steps still run, so planning edits, which use the admin token, go even
when points can't. A step that can't reach the server stops the run and backs off.

## 6.2 Walking a boundary on the phone

```mermaid
stateDiagram-v2
    [*] --> Active: Start walk<br/>(new walk_id, points tagged)
    Active --> Waiting: Finish walk<br/>(count fixed)
    Active --> Abandoned: Abandon
    Waiting --> Abandoned: Abandon
    Waiting --> Waiting: walk points still UNSENT,<br/>or 409 walk_incomplete,<br/>or no network
    Waiting --> Finished: all points sent, then finish<br/>with point_count = points not rejected
    Waiting --> Refused: 422 walk_too_small<br/>or walk_self_intersecting
    Waiting --> Failed: other 4xx<br/>(e.g. walk_count_mismatch),<br/>or every walk point rejected
    Finished --> [*]: use as farm boundary,<br/>new section or section re-walk
    Refused --> [*]: walk again
    Failed --> [*]: walk again
    Abandoned --> [*]: points still uploaded<br/>as normal track
```

## 6.3 Planning edits made offline

```mermaid
flowchart TD
    A["Farmer saves an edit<br/>(phone makes its UUID)"] --> Q[("Planning queue<br/>in the order made")]
    Q --> R{"Does everything it refers to exist?<br/>(plan, section, event created on the server,<br/>walk finished)"}
    R -- "not yet" --> Skip["Skip for now,<br/>send unrelated edits"]
    Skip --> Q
    R -- "it was refused,<br/>or its walk failed" --> Blocked["BLOCKED<br/>shown with the reason"]
    R -- yes --> Send["Send with the admin token"]
    Send --> O{"Server answer"}
    O -- "201 created / 200 same as before" --> Done["DONE"]
    O -- "no network, timeout, 5xx" --> Retry["Retry later,<br/>same ID, same content"]
    Retry --> Q
    O -- "other 4xx<br/>e.g. section_overlap, id_conflict" --> Refused["REFUSED<br/>server's reason shown;<br/>walk again or discard"]
    Refused --> Blocked
```

Copied plans: the server gives each copied section the ID
`uuid5(new plan ID, old section ID)`, so the phone works out the same IDs and can queue
status events for a copied plan before the copy has even reached the server.

## 6.4 Which token goes where

```mermaid
flowchart LR
    DT["Device token"] --> W["POST /api/device/walks/{id}/finish"]
    DT --> P["POST /api/device/points<br/>(walk points carry walk_id)"]
    AT["Admin token<br/>(planning screens appear<br/>only when it is saved)"] --> F["/api/farm, /api/farm/boundaries"]
    AT --> PL["/api/plans, /api/plans/{id}/copy"]
    AT --> SE["/api/sections/..., events"]
```
