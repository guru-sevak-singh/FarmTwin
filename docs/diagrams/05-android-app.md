# 5. Android app: tracking and sync (change `android-tracking-app`)

**In one sentence:** the phone records its own satellite fixes once a second, saves every
one on the phone first, and sends them to the backend whenever it can be reached, so
nothing is lost while the server sleeps or the field has no signal.

Boundary walks, the map and planning on the phone come in the next change: see
[6. Android app: walks and planning](06-android-walks-planning.md).

Specs: `openspec/changes/android-tracking-app/specs/` (phone-setup, phone-gps-recording,
phone-point-sync, and a new `GET /api/device/me` in api-access). Code: `android/`
(`recording/`, `sync/`, `setup/`, `data/`, `ui/`), plus `backend/src/farmtwin/api/routes/device.py`.

## 5.1 Inside the phone

```mermaid
flowchart TB
    GNSS["Phone's satellite receiver<br/>(GPS provider, 1 fix per second,<br/>no Google Play services)"]
    Svc["Recording service<br/>(foreground, with notification)"]
    UI["Screens<br/>Home, Setup, Permissions, Sync details"]
    Keys["Token store<br/>device token + optional admin token<br/>(encrypted with a hardware key)"]
    Pts[("On-phone database<br/>points: UNSENT / SYNCED /<br/>REJECTED / CONFLICT")]
    Sync["Sync engine<br/>one run at a time<br/>(step 1: points; the next change<br/>adds walks and planning)"]
    API["FarmTwin backend<br/>on Render"]

    GNSS --> Svc
    UI -- "start / stop" --> Svc
    Svc -- "save first, then send" --> Pts
    Pts --> Sync
    Keys --> Sync
    Sync <--> API
    Sync -- "unsent count, last upload,<br/>server state, clock warning" --> UI
```

## 5.2 Sending points

```mermaid
sequenceDiagram
    autonumber
    participant S as Recording service
    participant DB as Phone database
    participant E as Sync engine
    participant API as Backend
    S->>DB: save point (UUID, satellite time), committed
    Note over E: every 10 s while recording,<br/>or when the network returns
    E->>DB: up to 500 UNSENT points, oldest first
    E->>API: POST /api/device/points (device token)
    alt server asleep, no network, timeout or 5xx
        API--xE: no answer in time
        Note over E: keep them UNSENT, wait 5 s, 10 s ... up to 5 min,<br/>then send exactly the same batch again
    else 200 with a list for every point
        API-->>E: accepted / duplicates / rejected / conflicts
        E->>DB: accepted + duplicates → SYNCED
        E->>DB: rejected → REJECTED (reason shown, never resent)
        E->>DB: conflicts → CONFLICT (shown, never resent)
    else 401
        API-->>E: token not accepted
        Note over E: stop sending, keep recording,<br/>ask for a new device token
    else any other 4xx for the whole batch
        API-->>E: error code and message
        Note over E: pause uploads, keep every point UNSENT,<br/>show the error on Home. "Sync now" or<br/>reopening the app tries again
    end
```

## 5.3 Recording keeps going

```mermaid
flowchart TD
    Start["Farmer taps Start"] --> Flag[("'should be recording' = yes")]
    Stop["Farmer taps Stop"] --> Off[("'should be recording' = no")]
    Flag --> Svc["Recording service runs<br/>(notification shown)"]
    Boot["Phone restarted<br/>and unlocked"] --> Check{"'should be<br/>recording'?"}
    Kill["Android or Motorola<br/>killed the app<br/>(service restarts itself: START_STICKY)"] --> Check
    Timer["Watchdog every 15 minutes<br/>(WorkManager)"] --> Check
    Open["Farmer opens the app"] --> Check
    Check -- yes --> Ready{"Precise location<br/>and location on?"}
    Check -- no --> Idle["Stay off"]
    Ready -- no --> Warn2["Stay off:<br/>Home says what to change"]
    Ready -- yes --> BG{"Location allowed<br/>'all the time',<br/>or the app is open?"}
    BG -- yes --> Svc
    BG -- no --> Warn["Can't restart by itself:<br/>Home warns the farmer"]
```

## 5.4 Checking the tokens at setup

```mermaid
sequenceDiagram
    autonumber
    actor F as Farmer
    participant P as Phone
    participant API as Backend
    F->>P: enter server address, device token,<br/>optional admin token
    P->>API: GET /api/device/me (device token)
    alt token OK
        API-->>P: 200 device_id, name, server_time
        Note over P: device token works.<br/>Warn if the phone clock is off by more than 60 s
    else wrong or revoked
        API-->>P: 401
        Note over P: "Device token not accepted"
    else no answer (server asleep, no signal)
        Note over P: saved as "not checked yet".<br/>Recording can start, check again later
    end
    P->>API: GET /api/units (admin token, if entered)
    API-->>P: 200 = admin token works, 401 = wrong
```

## 5.5 Which token goes where

```mermaid
flowchart LR
    DT["Device token<br/>(required)"] --> P["POST /api/device/points"]
    DT --> ME["GET /api/device/me<br/>(new: token and clock check)"]
    AT["Admin token<br/>(optional)"] --> U["GET /api/units<br/>(admin token check)"]
    AT -. "used by the next change" .-> PL["farm, plans, sections,<br/>status events"]
```
