# FarmTwin flow diagrams

Pictures first, documents second. These diagrams explain FarmTwin to someone new
before they read any spec. They're kept up to date with every code change and every
archived OpenSpec change (see "Keeping them current" below).

| # | Diagram | What it explains | Status |
|---|---|---|---|
| 1 | [System overview](01-system-overview.md) | The parts of FarmTwin and how data moves between them | Backend live, phone tracking built, walks and dashboard planned |
| 2 | [How we work](02-dev-workflow.md) | Idea → OpenSpec → branch → PR → CI → merge → deploy | In use |
| 3 | [Tracking core](03-tracking-core.md) | GPS upload, quality flags, history, live feed, data model | **Built** (change 1, archived) |
| 4 | [Farm planning](04-farm-planning.md) | Boundary walks, plans, sections, status log, point lookup, data model | **Built** (change 2, archived) |
| 5 | [Android app: tracking and sync](05-android-app.md) | Recording on the phone, resuming after restarts, offline point sync, token checks | **Built** (change 3) |
| 6 | [Android app: walks and planning](06-android-walks-planning.md) | Walks on the phone, the map, the planning queue | **BUILT, being tested** (change 4) |
| 7 | [Web dashboard](07-dashboard.md) | Opening the page, live movement, past tracks, farm and sections in 3D, moving machine models | **BUILT, being tested** (change 5); 7.6 is change `dashboard-machine-models` |

## How to view them

- **On GitHub:** open any file above. GitHub draws the diagrams automatically.
- **In VS Code:** install the free "Markdown Preview Mermaid Support" extension, then open the file and press `Ctrl+Shift+V`.
- **As an image for slides or chat:** copy the text inside a ` ```mermaid ` block into <https://mermaid.live> (free, open source) and use *Actions → PNG / SVG*.

Diagrams are written in [Mermaid](https://mermaid.js.org), a free, open-source text format, so they live in Git next to the code and change in the same pull request.

## Keeping them current

- Every pull request that changes behaviour updates the matching diagram in the same PR.
- Every OpenSpec change ends with a task to update these diagrams, and is not archived until they match what was built.
- A diagram of planned work is marked **PLANNED** at the top; when the change is archived, that label goes and the diagram is checked against the code.
