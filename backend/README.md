# FarmTwin backend

FastAPI + PostgreSQL/PostGIS (Neon) service for FarmTwin's GPS tracking core.
Everything Python-related is managed with **uv**; never use pip.

All commands below are PowerShell and are run from the `backend` folder:

```powershell
cd D:\projects\FarmTwin\backend
```

## Configuration

Settings come from environment variables or `backend\.env` (gitignored). See
[.env.example](.env.example) for every variable. To put a Neon connection string into
`.env` without pasting it anywhere visible, copy it in Neon's **Connect to branch**
dialog (connection pooling **off**), then run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\set-env-from-clipboard.ps1 DATABASE_URL
```

Use `FARMTWIN_TEST_DATABASE_URL` instead of `DATABASE_URL` for the `test` branch.

## Admin commands (`farmtwin-admin`)

The admin tool runs on your PC and talks directly to the database in `DATABASE_URL`.
There is no admin web page, and Render's free tier has no shell, so this is the
only way to manage devices. To run against a different settings file, put
`--env-file` before the command, for example
`uv run farmtwin-admin --env-file .env.production device list`.

### Admin token (for the dashboard)

```powershell
uv run farmtwin-admin admin-token new
```

Prints a new admin token and its SHA-256 hash:

- Keep the **token** private, for example in a password manager. The dashboard asks for it.
- Put the **hash** line `FARMTWIN_ADMIN_TOKEN_SHA256=...` into `backend\.env`, and into
  Render's environment settings in production, then restart the server.

Only the hash is stored anywhere. Running the command again replaces the token
once you update the hash.

### Devices

Register a phone. The device token is printed **once** and must then be entered in the
phone app:

```powershell
uv run farmtwin-admin device register "Moto G45"
```

List devices (tokens are never shown):

```powershell
uv run farmtwin-admin device list
```

Give a device a new token (for example if the phone was lost). The old token stops
working immediately:

```powershell
uv run farmtwin-admin device rotate "Moto G45"
```

Revoke a device for good. Its token stops working immediately; its recorded GPS points
are kept. A revoked device cannot be reactivated, so register a new one instead. Add `--yes`
to skip the confirmation question:

```powershell
uv run farmtwin-admin device revoke "Moto G45"
```

Devices can be referred to by name or by ID.
