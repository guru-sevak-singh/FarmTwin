package farm.farmtwin.app.recording

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.location.LocationManager
import android.os.Build
import android.os.PowerManager
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat

/** What the phone currently allows (spec phone-gps-recording, design D3). */
data class PermissionState(
    val precise: Boolean,
    val approximateOnly: Boolean,
    val background: Boolean,
    val notifications: Boolean,
    val locationOn: Boolean,
    val batteryExempt: Boolean,
)

object Permissions {
    fun state(context: Context): PermissionState {
        val fine = granted(context, Manifest.permission.ACCESS_FINE_LOCATION)
        val coarse = granted(context, Manifest.permission.ACCESS_COARSE_LOCATION)
        val lm = context.getSystemService(LocationManager::class.java)
        val pm = context.getSystemService(PowerManager::class.java)
        return PermissionState(
            precise = fine,
            approximateOnly = coarse && !fine,
            background = granted(context, Manifest.permission.ACCESS_BACKGROUND_LOCATION),
            notifications = Build.VERSION.SDK_INT < 33 || granted(context, Manifest.permission.POST_NOTIFICATIONS),
            locationOn = lm != null && LocationManagerCompat.isLocationEnabled(lm),
            batteryExempt = pm?.isIgnoringBatteryOptimizations(context.packageName) ?: false,
        )
    }

    /** The first step's request: precise location, and notifications on Android 13+. */
    fun firstStep(): Array<String> = buildList {
        add(Manifest.permission.ACCESS_FINE_LOCATION)
        add(Manifest.permission.ACCESS_COARSE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
    }.toTypedArray()

    private fun granted(context: Context, permission: String) =
        ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED
}
