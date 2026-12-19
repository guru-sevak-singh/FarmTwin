# 4. Farm planning (built: change `backend-farm-planning`)

**In one sentence:** the tracking core knows *where machines go*; farm planning teaches
the server *what the land is*: the farm outline, how it's split into sections each
season, what grows in each, and what stage it's at.

Specs: `openspec/specs/` (boundary-walk, farm-boundary,
season-planning, field-sections, section-status, area-units, point-location, and
changes to gps-ingestion and gps-quality). Code: `backend/src/farmtwin/services/`
(walks, farm, plans, sections, status, locate, areas).

## 4.1 The big picture

```mermaid
flowchart TD
    Walk["Boundary walk<br/>(phone GPS points tagged with a walk_id)"]
    Walk --> FB["Farm boundary<br/>version 1, 2, 3 ...<br/>(every version kept)"]
    Walk --> SB["Section boundary<br/>(stored exactly as walked)"]
    FB --> Plan["Season plan<br/>e.g. Rabi 2026-27<br/>checked against one farm boundary version"]
    Plan --> Sec["Sections<br/>crop + purpose + boundary"]
    SB --> Sec
    Sec --> Log["Status log<br/>planned, sown, growing,<br/>harvested ... (append-only)"]
    Plan --> Locate["Point location<br/>which section was this GPS point in?"]
    Sec --> Locate
```

## 4.2 Walking a boundary

```mermaid
sequenceDiagram
    autonumber
    actor F as Farmer
    participant P as Phone
    participant API as Backend
    F->>P: start walk (phone makes walk_id W)
    loop while walking the edge
        P->>P: save point with walk_id W locally
        P->>API: POST /api/device/points (walk_id W)
    end
    F->>P: finish walk (300 points recorded)
    P->>API: POST /api/device/walks/W/finish {point_count: 300}<br/>(device token)
    alt only 200 points have arrived so far
        API-->>P: 409 walk_incomplete (stored 200, expected 300)
        Note over P: phone keeps syncing, then retries
    else all 300 arrived
        API->>API: build polygon from CLEAN points only
        API-->>P: polygon + area (m2, ha, acres, killa) + point counts<br/>+ closing_overlap (what was cut where the walk closed, or null)
        Note over API: walk saved, and finishing again<br/>returns the same result
    end
```

Walk points are checked against a **walking speed limit (15 km/h)** instead of the
tractor's, so a GPS spike during a walk is flagged even if the phone is assigned to a
fast machine. Flagged points are left out of the shape. Only points from the phone that
finishes the walk count, and a count that doesn't match exactly is refused
(`walk_incomplete` if fewer arrived, `walk_count_mismatch` if more).

**Closing overlap** (change `boundary-walk-closing-overlap`): most walkers step a little
past their starting point when they close the loop, so the first and last metres of the
path cross. If every crossing lies within the first and last 10 m of the path, the
server cuts the ring at the crossing and reports what it cut in `closing_overlap` (null
when nothing was cut). Any other crossing is still refused. Raw points are never changed.

```mermaid
flowchart TD
    A["Walk W's points with NO quality flags,<br/>in time order"] --> B["Drop points within 0.5 m<br/>of the previous kept one<br/>(standing still adds zigzags)"]
    B --> C{"At least 4 points left?"}
    C -- no --> E1["422 walk_too_small"]
    C -- yes --> D["Close the ring back to the first point"]
    D --> V{"Does the ring<br/>cross itself?"}
    V -- yes --> CO{"Only where the first 10 m<br/>meet the last 10 m of path?<br/>(walker stepped past the start)"}
    CO -- yes --> T["Cut the ring at that crossing,<br/>leave out the overshoot,<br/>report it in closing_overlap"]
    T --> V2{"Does the trimmed ring<br/>still cross itself?"}
    V2 -- yes --> E2
    V2 -- no --> S
    CO -- no --> E2["422 walk_self_intersecting<br/>+ where it crosses<br/>(any other crossing: walk again)"]
    V -- no --> S{"Area at least 10 m2?"}
    S -- no --> E1
    S -- yes --> OK["Walk polygon (counter-clockwise)<br/>+ area on the WGS84 ellipsoid<br/>saved once, never changed"]
```

## 4.3 Adding a section: the 0.5 m tolerance

Decided at review: **no snapping**. A boundary is stored exactly as walked. Small GPS
differences are allowed only where they're thin. The checks run on copies converted to
the farm's UTM zone (metres); nothing converted is stored.

```mermaid
flowchart TD
    S["New section from a finished walk<br/>(admin token)"] --> O["Part outside the plan's farm boundary?<br/>Overlap with other active sections of the same plan?"]
    O --> W{"Is each such region<br/>nowhere wider than 0.5 m?<br/>(shrink it by 0.25 m on every side:<br/>is anything left?)"}
    W -- "nothing left: GPS noise" --> Keep["Accepted, stored as walked"]
    W -- "something left, outside the farm" --> E1["422 section_outside_farm<br/>+ area outside"]
    W -- "something left, overlaps a section" --> E2["422 section_overlap<br/>+ which section(s) + overlap area"]
```

```mermaid
flowchart LR
    subgraph OK["Accepted"]
        o1["200 m long, 0.3 m wide strip<br/>along a shared bund"]
    end
    subgraph NO["Rejected"]
        n1["3 m long, 2 m deep bite<br/>into the neighbour"]
        n2["Shared bund walked twice,<br/>2-3 m apart (typical phone GPS)"]
    end
```

The last case is a known limit of the prototype. The tolerance is a setting:
`farmtwin-admin settings set --section-tolerance-m`. Snapping can come later as its
own change.

Re-walking a section (`PUT /api/sections/{id}/boundary`) runs the same checks, ignoring
the section itself; its old boundary stays in its history. A removed section is kept
and readable, but no longer blocks its land.

## 4.4 Season plans and copying

```mermaid
flowchart LR
    subgraph Old["Rabi 2025-26 (unchanged)"]
        A1["Section A: wheat<br/>sown, growing, harvested"]
        B1["Section B: fodder<br/>sown, harvested"]
    end
    subgraph New["Rabi 2026-27 (copy)"]
        A2["Section A: wheat<br/>status: none yet"]
        B2["Section B: fodder<br/>status: none yet"]
    end
    A1 -- "boundary, crop, purpose" --> A2
    B1 -- "boundary, crop, purpose" --> B2
```

A copy takes boundaries, crops and purposes of the sections that aren't removed, but
**not statuses**: copied sections start blank. Copying never changes the source plan.
Each copied section's ID is made from the new plan's ID and the source section's ID,
so a retried copy returns the same section IDs and is safe offline.

## 4.5 Status log: append only

```mermaid
flowchart TD
    E1["sown<br/>happened 3 Nov"] --> E2["growing<br/>happened 1 Dec"]
    E2 --> E3["harvested<br/>entered by mistake"]
    E3 --> R["retract event<br/>(points at 'harvested')"]
    R --> C["Current status = latest NOT-retracted event<br/>by happened_at (ties: entered_at, then id)<br/>= growing"]
```

Nothing is ever edited or deleted. A mistake stays visible, marked as retracted, and
can be retracted only once (`already_retracted`). Events can be backdated, but not more
than 1 hour into the future (`happened_at_in_future`), and statuses may come in any order.

## 4.6 "Which section was this point in?" `GET /api/locate`

```mermaid
flowchart TD
    Q["GPS point (point_id)<br/>or lat, lon, at"] --> T["Convert the time to the farm's date<br/>(Asia/Kolkata)"]
    T --> P{"Which plans are active on that date?<br/>has a start date, not archived,<br/>start &lt;= date &lt;= end (or open end)"}
    P --> S["In each active plan: non-removed sections<br/>whose CURRENT boundary covers the point<br/>(within 1 cm counts, so edges are inside)"]
    S --> Out["in_farm: true/false<br/>+ list of (plan, section, crop, purpose)"]
```

- A plan **without a start date is a draft** and is never used here.
- 00:30 on 1 Nov in India is still 31 Oct in UTC: the Indian date is what counts.
- Plans may overlap in time, so a point can be in sections of more than one plan.
- A point on an edge shared by two sections, or in an overlap within the tolerance,
  returns both sections.

## 4.7 Who can do what

```mermaid
flowchart LR
    subgraph Phone["Phone holds two tokens"]
        DT["Device token"]
        AT1["Admin token<br/>(admin sign-in screen,<br/>change 3)"]
    end
    Dash["Dashboard<br/>admin token"]
    DT --> U["Upload points (with walk_id)<br/>Finish a walk"]
    AT1 --> PL["Farm, plans, sections,<br/>status events, locate"]
    Dash --> PL
```

Only the admin edits planning data. Every write carries an ID made by the client, so
the phone can queue planning edits offline and retry them safely, just like GPS points:
a repeat returns the stored result (200), and the same ID with different content is
refused (409 `id_conflict`).

## 4.8 Data model

```mermaid
erDiagram
    farm ||--o{ farm_boundary : "versions 1, 2, 3 ..."
    farm ||--o{ season_plan : "has"
    farm_boundary ||--o{ season_plan : "checked against"
    season_plan ||--o{ section : "divided into"
    section ||--o{ section_boundary : "history (one is current)"
    section ||--o{ section_status_event : "status log"
    walk ||--o{ farm_boundary : "source"
    walk ||--o{ section_boundary : "source"
    gps_point }o--o| walk : "walk_id"

    farm {
        uuid id PK
        text name
        text timezone "Asia/Kolkata"
    }
    walk {
        uuid id PK "made by the phone"
        uuid device_id FK
        int point_count
        geography polygon "from clean points"
        float area_m2 "ellipsoid"
    }
    farm_boundary {
        uuid id PK
        int version
        uuid walk_id FK
        geography geog
        float area_m2
    }
    season_plan {
        uuid id PK
        text agricultural_year "2026-27"
        text season_type "rabi, kharif, zaid, other"
        date start_date "null = draft"
        date end_date
        bool archived
        uuid source_plan_id "if copied"
    }
    section {
        uuid id PK
        text crop
        text purpose
        uuid current_boundary_id FK
        timestamptz removed_at
    }
    section_boundary {
        uuid id PK
        uuid walk_id FK
        geography geog "exactly as walked"
        float area_m2
    }
    section_status_event {
        uuid id PK
        text kind "status / retract"
        text status
        uuid retracts "the event it corrects"
        timestamptz happened_at
        timestamptz entered_at
        timestamptz received_at
    }
```

`walk` (once finished), `farm_boundary`, `section_boundary` and `section_status_event`
have triggers that refuse every UPDATE and DELETE. Only a section's name, crop,
purpose, current boundary and removal, and a plan's fields, can change.
