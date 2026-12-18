# 4. Farm planning (PLANNED: change `backend-farm-planning`, approved, not built yet)

> **PLANNED.** This shows the approved design in
> `openspec/changes/backend-farm-planning/`. When the change is archived, this banner
> is removed and every diagram is checked against the code.

**In one sentence:** the tracking core knows *where machines go*; farm planning teaches
the server *what the land is*: the farm outline, how it's split into sections each
season, what grows in each, and what stage it's at.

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
        API-->>P: polygon + area (m2, ha, acres, killa) + point counts
    end
```

Walk points are checked against a **walking speed limit (15 km/h)** instead of the
tractor's, so a GPS spike during a walk is flagged even if the phone is assigned to a
fast machine. Flagged points are left out of the shape.

```mermaid
flowchart TD
    A["Walk W's points with NO quality flags,<br/>in time order"] --> B["Drop points within 0.5 m<br/>of the previous kept one<br/>(standing still adds zigzags)"]
    B --> C{"At least 4 points<br/>and 10 m2?"}
    C -- no --> E1["422 walk_too_small"]
    C -- yes --> D["Close the ring"]
    D --> V{"Does the ring<br/>cross itself?"}
    V -- yes --> E2["422 walk_self_intersecting<br/>+ where it crosses<br/>(never auto-repaired: walk again)"]
    V -- no --> OK["Walk polygon + geodesic area"]
```

## 4.3 Adding a section: the 0.5 m tolerance

Decided at review: **no snapping**. A boundary is stored exactly as walked. Small GPS
differences are allowed only where they're thin.

```mermaid
flowchart TD
    S["New section from a finished walk<br/>(admin token)"] --> O["Part outside the farm?<br/>Overlap with other sections of the same plan?"]
    O --> W{"Is each such region<br/>nowhere wider than 0.5 m?"}
    W -- "yes (GPS noise)" --> Keep["Accepted, stored as walked"]
    W -- "no, outside the farm" --> E1["422 section_outside_farm<br/>+ area outside"]
    W -- "no, overlaps a section" --> E2["422 section_overlap<br/>+ which section + overlap area"]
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

A copy takes boundaries, crops and purposes, but **not statuses**: copied sections
start blank. Copying never changes the source plan. A retried copy returns the same
section IDs, so it's safe offline.

## 4.5 Status log: append only

```mermaid
flowchart TD
    E1["sown<br/>happened 3 Nov"] --> E2["growing<br/>happened 1 Dec"]
    E2 --> E3["harvested<br/>entered by mistake"]
    E3 --> R["retract event<br/>(points at 'harvested')"]
    R --> C["Current status = latest NOT-retracted event<br/>by happened_at = growing"]
```

Nothing is ever edited or deleted. A mistake stays visible, marked as retracted.
Events can be backdated, and statuses may come in any order.

## 4.6 "Which section was this point in?" `GET /api/locate`

```mermaid
flowchart TD
    Q["GPS point recorded at time t<br/>(or lat, lon, at)"] --> T["Convert t to the farm's date<br/>(Asia/Kolkata)"]
    T --> P{"Which plans are active on that date?<br/>has a start date, not archived,<br/>start &lt;= date &lt;= end (or open end)"}
    P --> S["In each active plan: sections<br/>whose current boundary covers the point"]
    S --> Out["in_farm: true/false<br/>+ list of (plan, section, crop, purpose)"]
```

- A plan **without a start date is a draft** and is never used here.
- 00:30 on 1 Nov in India is still 31 Oct in UTC: the Indian date is what counts.
- Plans may overlap in time, so a point can be in sections of more than one plan.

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
the phone can queue planning edits offline and retry them safely, just like GPS points.
