package farm.farmtwin.app

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.preferencesDataStore
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.KeystoreTokenCipher
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.recording.LiveRecordingStatus
import farm.farmtwin.app.recording.RecordingController
import farm.farmtwin.app.setup.TokenChecker
import farm.farmtwin.app.sync.PointSyncStep
import farm.farmtwin.app.sync.SyncEngine
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.Dispatchers

private val Context.settingsStore: DataStore<Preferences> by preferencesDataStore(name = "settings")
private val Context.tokenStore: DataStore<Preferences> by preferencesDataStore(name = "tokens")

/** Manual wiring, no dependency-injection framework (design D9). One per process. */
class AppContainer(context: Context) {
    private val app = context.applicationContext

    val clock: Clock = Clock.SYSTEM
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    val db: FarmTwinDatabase by lazy { FarmTwinDatabase.open(app) }
    val settings = AppSettings(app.settingsStore)
    val tokens by lazy { TokenStore(app.tokenStore, KeystoreTokenCipher()) }
    val api by lazy { ApiClient(ApiClient.httpClient(BuildConfig.DEBUG)) { settings.current().serverUrl } }
    val tokenChecker by lazy { TokenChecker(api, tokens, settings, clock) }
    val syncEngine by lazy {
        // Ordered steps (design D5): the next change appends walk finishes and the planning queue.
        SyncEngine(listOf(PointSyncStep(db, api, tokens, settings, tokenChecker, clock)), settings, clock)
    }
    val recording = RecordingController(app, settings)
    val live = LiveRecordingStatus()
}
