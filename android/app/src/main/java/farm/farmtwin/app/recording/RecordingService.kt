package farm.farmtwin.app.recording

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationManager
import android.os.BatteryManager
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.core.location.LocationListenerCompat
import androidx.core.location.LocationManagerCompat
import androidx.core.location.LocationRequestCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import farm.farmtwin.app.FarmTwinApp
import farm.farmtwin.app.MainActivity
import farm.farmtwin.app.R
import farm.farmtwin.app.data.PointMapper
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * Records the phone's own satellite fixes once per second (design D2, D3): a foreground
 * service of type `location` with a partial wake lock, restarted by Android (START_STICKY).
 * Every fix is committed to the database before anything is sent.
 */
class RecordingService : LifecycleService() {
    private lateinit var locationManager: LocationManager
    private var wakeLock: PowerManager.WakeLock? = null
    private var locationThread: ExecutorService? = null
    private var syncLoop: Job? = null
    private var listening = false

    private val container get() = (application as FarmTwinApp).container

    private val listener = object : LocationListenerCompat {
        override fun onLocationChanged(location: Location) = record(location)
        override fun onProviderEnabled(provider: String) = container.live.providerEnabled(true)
        override fun onProviderDisabled(provider: String) = container.live.providerEnabled(false)
    }

    override fun onCreate() {
        super.onCreate()
        locationManager = getSystemService(LocationManager::class.java)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        if (intent?.action == ACTION_REPOST_NOTIFICATION) {
            if (listening) notificationManager().notify(NOTIFICATION_ID, notification())
            return START_STICKY
        }
        if (!startForegroundSafely()) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (!listening) startListening()
        return START_STICKY
    }

    private fun startForegroundSafely(): Boolean {
        if (!hasPrecise()) return false
        return try {
            ServiceCompat.startForeground(
                this,
                NOTIFICATION_ID,
                notification(),
                ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION,
            )
            true
        } catch (e: Exception) {
            // Android refuses a location service started from the background without
            // "Allow all the time" (or a battery-optimisation exemption): see design D3.
            Log.w(TAG, "Could not start recording in the foreground", e)
            false
        }
    }

    @SuppressLint("MissingPermission", "WakelockTimeout") // precise location checked in startForegroundSafely
    private fun startListening() {
        listening = true
        isRunning = true
        container.live.started()
        wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "FarmTwin:recording")
            .apply { acquire() }
        val thread = Executors.newSingleThreadExecutor { r -> Thread(r, "farmtwin-gps") }
        locationThread = thread
        container.live.providerEnabled(locationManager.isProviderEnabled(LocationManager.GPS_PROVIDER))
        // GPS provider only: raw satellite fixes, never network or Wi-Fi positions (design D2).
        LocationManagerCompat.requestLocationUpdates(
            locationManager,
            LocationManager.GPS_PROVIDER,
            LocationRequestCompat.Builder(INTERVAL_MS)
                .setMinUpdateIntervalMillis(INTERVAL_MS)
                .setMinUpdateDistanceMeters(0f)
                .setQuality(LocationRequestCompat.QUALITY_HIGH_ACCURACY)
                .build(),
            thread,
            listener,
        )
        // Upload at least every 10 s while recording (spec phone-point-sync); the engine
        // itself respects the back-off while the server is away.
        syncLoop = lifecycleScope.launch {
            while (isActive) {
                delay(SYNC_EVERY_MS)
                runCatching { container.syncEngine.runOnce() }
                    .onFailure { Log.w(TAG, "Sync run failed", it) }
            }
        }
    }

    /** On the GPS thread: every fix is stored, none dropped or smoothed (spec phone-gps-recording). */
    private fun record(location: Location) {
        if (location.provider != LocationManager.GPS_PROVIDER) return
        val fix = farm.farmtwin.app.data.Fix.fromLocation(location)
        val battery = batteryPct()
        try {
            var accuracy: Double? = null
            // committed in its own transaction, tagged with the active boundary walk if any
            container.walks.insertPoint { walkId ->
                PointMapper.toPoint(fix = fix, batteryPct = battery, walkId = walkId).also { accuracy = it.accuracyM }
            }
            container.live.fix(SystemClock.elapsedRealtime(), accuracy)
        } catch (e: Exception) {
            Log.e(TAG, "Could not store a fix", e)
        }
    }

    private fun batteryPct(): Int? = getSystemService(BatteryManager::class.java)
        ?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        ?.takeIf { it in 0..100 }

    @SuppressLint("MissingPermission") // removing updates needs no permission check
    override fun onDestroy() {
        if (listening) {
            LocationManagerCompat.removeUpdates(locationManager, listener)
            locationThread?.shutdown()
            wakeLock?.takeIf { it.isHeld }?.release()
            syncLoop?.cancel()
        }
        listening = false
        isRunning = false
        container.live.stopped()
        super.onDestroy()
    }

    override fun onBind(intent: Intent): IBinder? {
        super.onBind(intent)
        return null
    }

    private fun hasPrecise() = ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) ==
        PackageManager.PERMISSION_GRANTED

    private fun notificationManager() = getSystemService(NotificationManager::class.java)

    private fun notification(): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        // Android 14+ lets the farmer swipe a service notification away: put it straight back.
        val repost = PendingIntent.getService(
            this, 1, Intent(this, RecordingService::class.java).setAction(ACTION_REPOST_NOTIFICATION),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(getString(R.string.notification_recording_title))
            .setContentText(getString(R.string.notification_recording_text))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(open)
            .setDeleteIntent(repost)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .build()
    }

    companion object {
        private const val TAG = "RecordingService"
        const val INTERVAL_MS = 1_000L // 1 Hz at all times, parked or moving (design D2)
        const val SYNC_EVERY_MS = 10_000L
        const val CHANNEL_ID = "recording"
        private const val NOTIFICATION_ID = 1
        private const val ACTION_REPOST_NOTIFICATION = "farm.farmtwin.app.REPOST_NOTIFICATION"

        /** True while the service is recording in this process. */
        @Volatile
        var isRunning: Boolean = false
            private set

        fun createChannel(context: Context) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                context.getString(R.string.notification_channel_recording),
                NotificationManager.IMPORTANCE_LOW,
            )
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }
}
