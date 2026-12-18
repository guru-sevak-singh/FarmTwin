# FarmTwin phone app (Android)

The phone is the "tractor" in Phase 1. It records its own satellite (GPS) fixes once per
second in a foreground service, stores every point on the phone first, and uploads them to
the FarmTwin backend in idempotent batches whenever the server can be reached.

Built by the OpenSpec change `android-tracking-app` (specs `phone-setup`,
`phone-gps-recording`, `phone-point-sync`). Boundary walks, the map and planning come in the
next change, `android-walks-planning`.

- Kotlin + Jetpack Compose, one `app` module, package `farm.farmtwin.app`
- minSdk 29 (Android 10), target and compileSdk 35 (Android 15, the Moto G45)
- Android's own `LocationManager` with the GPS provider: no Google Play services, no Google Maps
- Room (points), DataStore (settings, encrypted tokens), WorkManager (sync, watchdog,
  clean-up), OkHttp + kotlinx.serialization (API), all free and open source

## Set up on Windows (once)

1. Install **Android Studio** (it includes the Android SDK and a JDK, its "JBR").
2. In a PowerShell window, tell Gradle where that JDK is. This lasts for the window:

   ```powershell
   $env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
   ```

   To keep it for every new window (it goes into your user environment variables):

   ```powershell
   [Environment]::SetEnvironmentVariable("JAVA_HOME", "C:\Program Files\Android\Android Studio\jbr", "User")
   ```

3. `android/local.properties` tells Gradle where the SDK is. Android Studio writes it when
   it opens the project; it is not committed. To write it by hand:

   ```powershell
   Set-Content -Encoding ascii android\local.properties "sdk.dir=$($env:LOCALAPPDATA -replace '\\','\\')\\Android\\Sdk"
   ```

   The first build downloads Gradle 9.6.0 (into `%USERPROFILE%\.gradle`) and, if missing,
   Android platform 35 (into `%LOCALAPPDATA%\Android\Sdk\platforms\android-35`).

4. On the phone: Settings → About phone → tap "Build number" 7 times, then Settings →
   System → Developer options → turn on **USB debugging**. Connect it by USB and allow the
   computer when the phone asks.

## Commands (PowerShell, in `android/`)

| What | Command |
|---|---|
| Build the debug APK | `.\gradlew.bat assembleDebug` |
| Unit tests (JVM, Robolectric, about 1 minute) | `.\gradlew.bat testDebugUnitTest` |
| Lint | `.\gradlew.bat lintDebug` |
| Everything CI runs | `.\gradlew.bat lintDebug testDebugUnitTest assembleDebug` |
| Install on the connected phone | `& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install -r app\build\outputs\apk\debug\app-debug.apk` |
| List connected phones | `& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" devices` |

The APK is written to `android\app\build\outputs\apk\debug\app-debug.apk`. Test reports
are in `android\app\build\reports\tests\testDebugUnitTest\index.html`.

One unit test waits 50 seconds on purpose: it checks that an upload still succeeds when the
server takes 50 s to wake up, using the app's real timeouts.

## First start on the phone

1. **Setup:** the server address is `https://farmtwin.onrender.com`. Paste the device token
   printed by `uv run farmtwin-admin device register "<name>"` (run in `backend/`). The admin
   token is optional (planning comes in the next change). "Save and check" checks each token
   with the server; if the server is asleep or offline the token is saved as "not checked
   yet" and checked at the next contact. Tokens are stored encrypted with a key in the
   phone's hardware key store, shown only as their last 4 characters, and never backed up.
2. **Permissions:** precise location and notifications, then location "Allow all the time"
   (so recording resumes by itself after a restart), then the battery-optimisation exemption
   (Motorola stops background apps without it).
3. **Start recording.** The notification stays while recording. Home shows "Waiting for
   GPS" until the first fix, then the time since the last fix, its accuracy and the points
   recorded today, plus the unsent count, the last upload and the server state.

If the phone is lost, revoke its device token (`farmtwin-admin device revoke`) and, if an
admin token was saved on it, make a new admin token.

## Testing against the backend on the PC

The debug build allows plain `http://` to a private network address (192.168.x.x, 10.x.x.x,
172.16–31.x.x); the app refuses http to any public address. In `backend/`, with
`DATABASE_URL` pointing at a Neon branch that is **not** production:

```powershell
uv run uvicorn farmtwin.api.main:app --host 0.0.0.0
```

Find the PC's address with `ipconfig` (IPv4 address of the Wi-Fi adapter), put the phone on
the same Wi-Fi, and set the server address in Setup to `http://<that address>:8000`. Windows
Firewall may ask to allow Python on private networks: allow it.

## How it keeps every point

- Each fix is written to the phone's database, in its own transaction, before anything is
  sent. Recorded values never change; only a point's sync state does.
- Uploads go oldest first, at most 500 points a batch. The batch in flight is remembered, so a
  retry after a lost answer sends the same points byte for byte and the server reports them
  as duplicates.
- Network errors, timeouts and 5xx answers are retried after 5 s, doubling to at most 5 min.
  The app waits up to 100 s for an answer, because the free Render server takes 30–60 s to
  wake up.
- `rejected` and `conflicts` points stay on the phone, listed in Sync details, and are not
  resent. Another 4xx for a whole batch pauses uploads until "Sync now" or the next app start.
  A 401 stops sending until a new device token is saved; recording continues.
- Points the server confirmed are deleted 30 days after they were recorded. Unsent,
  rejected and conflicting points are never deleted.

## Field test results

Not run yet (task 6.2 of `android-tracking-app`): an hour in the tractor with the screen off,
a phone restart while recording, and an hour in airplane mode followed by sync, checked for
gaps and duplicates through `GET /api/history/points`.
