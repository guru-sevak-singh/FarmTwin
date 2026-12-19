# FarmTwin dashboard

A web page that shows the farm on a 3D map: where the tractor is now, where it has been, and
what each section is doing. It is **view only**: every change is still made on the phone.

How it works, in pictures: [docs/diagrams/07-dashboard.md](../docs/diagrams/07-dashboard.md).

## What it is made of

Everything is free and open source. `npm ci` puts all of it in `dashboard\node_modules`, which
is not committed; nothing is installed elsewhere on the computer.

| Tool | Why |
|---|---|
| React, TypeScript | The page itself: sign-in, lists, panels |
| MapLibre GL JS | The map background, farm boundary and sections |
| three.js | The moving machines, trails and tracks in 3D |
| OpenFreeMap | The map background, from OpenStreetMap data (no key; the phone uses it too) |
| temporal-polyfill | Dates and times in the farm's time zone |
| Vite | Runs the page while developing, and builds the files for the website |
| Vitest, Testing Library, ESLint | Tests and code checks |

## Running it on this PC (PowerShell, in `dashboard\`)

Install the tools. Needed the first time, and after `package-lock.json` changes:

```powershell
npm ci
```

Start the page, then open <http://localhost:5173>. Stop it with `Ctrl+C`:

```powershell
npm run dev
```

Browsers let the page read a backend only if that backend lists the page's address in
`FARMTWIN_DASHBOARD_ORIGINS`. The live backend does not list `http://localhost:5173`. So, for
development, run a backend on this PC with that address in `backend\.env` and
`DATABASE_URL` pointing at a Neon branch that is not production, and copy `.env.example` to
`.env.local` here.

## Machines and their 3D models

Each machine is drawn by its **type**, which is set when the machine is created. Run this in
`backend\` (it changes the live database):

```powershell
uv run farmtwin-admin machine create "My mower" --type mower
```

| Type | Also understood |
|---|---|
| `tractor` | any type not in this list, and a phone without a machine |
| `cultivator` | field cultivator |
| `rotavator` | rotovator, rotary tiller, tiller |
| `plough` | plow, mouldboard plough |
| `seed drill` | seeder |
| `sprayer` | boom sprayer |
| `mower` | lawn mower, grass cutter |
| `trolley` | trailer, wagon |
| `harvester` | combine, combine harvester |
| `axe` | person, worker, hand tool |

Capital letters, spaces and hyphens don't matter. Only something carrying a phone is shown:
assign the phone to the mower to see the mower. The models are our own drawings, in
`src/map/drawings.ts`. Their tools turn while the machine drives; the phone cannot tell
whether a tool is really switched on.

With all ten driving at once, a laptop with built-in Intel UHD graphics drew about 60 frames
per second (19 Dec 2026). When nothing drives, the 3D view is redrawn only every 5 seconds,
when the "last seen" times are updated.

## Checks

| Command | What it does |
|---|---|
| `npm test` | Every test, in a few seconds |
| `npm run lint` | Code checks |
| `npm run build` | Type check, then the website files in `dist\` |

CI runs all three on every pull request.

## Settings

| Setting | Meaning |
|---|---|
| `VITE_API_BASE_URL` | The backend's address. Default: `https://farmtwin.onrender.com`. It is public, because it ends up in the website's files: never put a token in a `VITE_` setting. |

The admin token is typed in on the page. It stays in that browser tab only, unless "Remember
on this computer" is ticked.

## Putting it on the web (Render static site, free)

1. Merge the change into `main`. The backend redeploys; nothing else changes yet.
2. Create the site. `render.yaml` in the repository describes it.
   - If the backend was made from the Blueprint, open **Blueprints** in Render and sync it.
     `farmtwin-dashboard` appears as a new service.
   - If the backend was made by hand, choose **New → Static Site**, pick this repository, and
     copy these from `render.yaml`: root directory `dashboard`, build command
     `npm ci && npm run build`, publish directory `dist`, the environment variable
     `VITE_API_BASE_URL`, and the three headers (under **Headers**).
3. Note the site's address, for example `https://farmtwin-dashboard.onrender.com`.
4. In the **backend** service, under **Environment**, set `FARMTWIN_DASHBOARD_ORIGINS` to that
   exact address, with no `/` at the end. The backend restarts.
5. Open the address and sign in with the admin token.

If the page keeps saying that the server cannot be reached while
<https://farmtwin.onrender.com/health> works, the address in step 4 does not match exactly.

To undo it, delete the static site or clear `FARMTWIN_DASHBOARD_ORIGINS`. No data is involved.
