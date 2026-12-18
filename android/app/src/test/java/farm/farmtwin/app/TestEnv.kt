package farm.farmtwin.app

import android.content.Context
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import farm.farmtwin.app.data.AesGcmCipher
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.setup.TokenChecker
import farm.farmtwin.app.sync.PointSyncStep
import farm.farmtwin.app.sync.SyncEngine
import farm.farmtwin.app.sync.WalkFinishStep
import farm.farmtwin.app.sync.PlanningQueueStep
import farm.farmtwin.app.sync.CacheRefreshStep
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockWebServer
import java.io.File
import java.nio.file.Files
import java.util.UUID
import javax.crypto.KeyGenerator

class FakeClock(var now: Long = 1_798_000_000_000L) : Clock {
    override fun nowMs() = now
}

/** Software AES-GCM with the same algorithm as the Keystore cipher (no Keystore on the JVM). */
fun testCipher() = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey().let { k -> AesGcmCipher { k } }

/**
 * Everything the sync and setup code needs, wired like AppContainer but with an in-memory
 * database, DataStores in a temporary folder, a fake clock and a MockWebServer.
 */
class TestEnv(
    val http: OkHttpClient = ApiClient.httpClient(debug = false),
    val db: FarmTwinDatabase = inMemoryDb(),
    /** A real server instead of the MockWebServer (the live check only). */
    val baseUrl: String? = null,
) : AutoCloseable {
    val dir: File = Files.createTempDirectory("farmtwin-test").toFile()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    val server = MockWebServer().apply { start() }
    val clock = FakeClock()
    val settings = AppSettings(PreferenceDataStoreFactory.create(scope = scope) { File(dir, "settings.preferences_pb") })
    val tokenFile = File(dir, "tokens.preferences_pb")
    val tokens = TokenStore(PreferenceDataStoreFactory.create(scope = scope) { tokenFile }, testCipher())
    val api = ApiClient(http) { baseUrl ?: server.url("/").toString().trimEnd('/') }
    val checker = TokenChecker(api, tokens, settings, clock)
    val pointSync = PointSyncStep(db, api, tokens, settings, checker, clock)
    val walkStep = WalkFinishStep(db, api, tokens, settings)
    val queueStep = PlanningQueueStep(db, api, tokens, settings, clock)
    val cacheStep = CacheRefreshStep(db, api, tokens, settings, clock) { queueStep.changedServer }
    val engine = SyncEngine(listOf(pointSync, walkStep, queueStep, cacheStep), settings, clock)
    val dao = db.pointDao()

    override fun close() {
        server.shutdown()
        db.close()
        scope.cancel()
        dir.deleteRecursively()
    }

    companion object {
        fun context(): Context = ApplicationProvider.getApplicationContext()

        fun inMemoryDb(): FarmTwinDatabase =
            Room.inMemoryDatabaseBuilder(context(), FarmTwinDatabase::class.java)
                .allowMainThreadQueries() // tests only; the app never touches the database on the main thread
                .build()
    }
}

/** A point recorded [i] seconds after a fixed start, with a few optional fields. */
fun testPoint(i: Int, startMs: Long = 1_796_000_000_000L): PointEntity = PointEntity(
    id = UUID.randomUUID().toString(),
    recordedAtMs = startMs + i * 1000L,
    lat = 30.7 + i * 1e-6,
    lon = 76.7 + i * 1e-6,
    accuracyM = 3.9,
    speedMps = if (i % 2 == 0) 1.25 else null,
    bearingDeg = if (i % 2 == 0) 90.5 else null,
    batteryPct = 80,
)
