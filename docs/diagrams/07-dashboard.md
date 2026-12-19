# 7. Web dashboard (change `dashboard-3d`)

> **BUILT, being tested.** Everything here is built and checked on the PC against the real
> backend code with made-up farm data. Putting it on the web and the check with the phone
> are still to do. When the change is archived, this banner goes and the diagrams are checked
> against the code.

**In one sentence:** open a web page on the computer and see the farm in 3D: where the
tractor is now, where it has been, and what each section is doing. It only looks; every
change is still made on the phone.

Specs: `openspec/changes/dashboard-3d/specs/` (dashboard-access, dashboard-live-view,
dashboard-track-history, dashboard-farm-view, and an addition to api-access). Code:
`dashboard/`, plus one small backend setting.

## 7.1 The parts

```mermaid
flowchart LR
    Site["Render static site<br/>(free, never sleeps)<br/>the web page files"]
    Tiles["OpenFreeMap<br/>OpenStreetMap background<br/>(free, no key)"]

    subgraph Browser["Your browser"]
        UI["React<br/>sign-in, lists, panels"]
        Map["MapLibre<br/>background, farm boundary, sections"]
        Three["three.js<br/>tractor, trails, tracks"]
        UI --> Map
        Map -- "same camera" --> Three
    end

    API["FarmTwin backend on Render<br/>(free, sleeps when idle)"]

    Site -- "page files" --> UI
    Tiles --> Map
    API -- "farm, plans, sections,<br/>history (read only)" --> UI
    API -- "live feed (WebSocket)" --> UI
```

The backend answers a web page only if the page's address is on its list
(`FARMTWIN_DASHBOARD_ORIGINS`), and only with the admin token.

## 7.2 Opening the dashboard

```mermaid
flowchart TD
    Open["Open the page<br/>(always loads)"] --> Awake{"Does the backend<br/>answer?"}
    Awake -- "not yet" --> Wait["Server is waking up,<br/>about a minute<br/>(after 3 minutes: cannot reach it)"]
    Wait -- "try again" --> Awake
    Awake -- yes --> Has{"Token saved?"}
    Has -- no --> Ask["Type the admin token<br/>(optional: remember on this computer)"]
    Ask --> Check{"Server accepts it?"}
    Has -- yes --> Check
    Check -- "401" --> Forget["Forget the token,<br/>say why"]
    Forget --> Ask
    Check -- yes --> Farm["Show the farm"]
```

## 7.3 Live movement, with no gaps

```mermaid
sequenceDiagram
    autonumber
    participant P as Phone
    participant API as Backend
    participant D as Dashboard

    D->>API: open live feed, send admin token
    API-->>D: ready
    D->>API: latest positions + last hour of track
    API-->>D: points
    Note over D: join both by point ID,<br/>so nothing is missing or double
    loop while the phone is online
        P->>API: new points
        API-->>D: the same points, live
        Note over D: marker moves to the newest good point
    end
    Note over D,API: connection lost: wait, reconnect,<br/>then start again from step 1
```

Which points move the tractor:

```mermaid
flowchart TD
    N["A live point arrives"] --> F{"Flagged?<br/>(poor accuracy,<br/>impossible jump ...)"}
    F -- yes --> X["Marker stays"]
    F -- no --> O{"Newer than the<br/>marker's point?"}
    O -- "no (late or old point)" --> T["Marker stays;<br/>added to the trail if<br/>within the last hour"]
    O -- yes --> M["Marker moves here<br/>and shows its time"]
    M --> A["No newer point for 2 minutes:<br/>marker turns inactive,<br/>last seen ..."]
```

## 7.4 Looking at a past track

```mermaid
flowchart LR
    Pick["Choose machine or phone,<br/>from and to<br/>(farm's time zone, max 31 days)"] --> Load["Load every page,<br/>show progress"]
    Load --> View{"View"}
    View -- "clean (default)" --> C["Good points only"]
    View -- raw --> R["Every point,<br/>flagged ones marked"]
    C --> Line["Lines stop at gaps"]
    R --> Line
    Line --> Click["Click a point:<br/>time, accuracy, speed, flags,<br/>which section it was in"]
```

## 7.5 Farm, plans and sections

```mermaid
flowchart TD
    Farm["Farm boundary<br/>name, version, area"] --> Plan["Season plan<br/>first choice: the newest one running today,<br/>else the newest"]
    Plan --> Sec["Sections, coloured by<br/>latest status"]
    Sec --> Panel["Click a section:<br/>crop, purpose, area, share of farm,<br/>latest status"]
    Panel --> Hist["Full status history<br/>(corrections shown, not hidden)"]
```

## 7.6 Moving 3D machines (change `dashboard-machine-models`)

> **BUILT, being tested.** Checked on the PC with ten made-up machines. The check with the
> phone is still to do.

Which model is shown, and how it moves:

```mermaid
flowchart TD
    P["New good points arrive<br/>(about 10 at a time)"] --> T{"Machine type<br/>has a model?"}
    T -- yes --> Own["Its own model:<br/>cultivator, mower, trolley ..."]
    T -- "no, or no machine" --> Tr["Tractor"]
    Own --> Reduced{"Computer set to<br/>reduce motion?"}
    Tr --> Reduced
    Reduced -- yes --> Jump["Goes straight to<br/>the newest point"]
    Reduced -- no --> Gap{"Gap of more than<br/>2 minutes?"}
    Gap -- yes --> Jump
    Gap -- no --> Drive["Follows the points in order,<br/>at the real pace,<br/>at most 10 seconds behind"]
    Drive --> Fast{"Really moving?<br/>(0.5 m/s or more)"}
    Fast -- yes --> Roll["Wheels roll, front wheels steer,<br/>tools turn"]
    Fast -- "no, only GPS wander" --> Still["Position follows,<br/>wheels and tools stay still"]
    Roll --> Stop["Stops at the newest point"]
    Still --> Stop
```

The moving tools are drawings: the phone cannot tell whether a tool is switched on.
