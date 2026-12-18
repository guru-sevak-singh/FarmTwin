package farm.farmtwin.app.ui

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import farm.farmtwin.app.R
import farm.farmtwin.app.recording.Permissions

/**
 * The permission flow in steps (design D3): precise location and notifications, then
 * "Allow all the time" (a separate settings step since Android 11), then battery optimisation.
 */
@Composable
fun PermissionsScreen(onBack: () -> Unit) {
    val context = LocalContext.current
    var p by remember { mutableStateOf(Permissions.state(context)) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { p = Permissions.state(context) }
    val refresh = { p = Permissions.state(context) }
    val first = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { refresh() }
    val background = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { refresh() }
    val done = stringResource(R.string.perm_done)

    ScreenScaffold(title = stringResource(R.string.permissions_title), onBack = onBack) {
        if (!p.locationOn) {
            WarningCard(stringResource(R.string.perm_location_off), stringResource(R.string.open_location_settings)) {
                openLocationSettings(context)
            }
        }
        SectionCard {
            Text(stringResource(R.string.perm_step1_title), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.perm_step1_text))
            if (p.approximateOnly) Text(stringResource(R.string.perm_approximate_only), color = MaterialTheme.colorScheme.error)
            if (p.precise && p.notifications) {
                Text(done)
            } else {
                Button(onClick = { first.launch(Permissions.firstStep()) }) { Text(stringResource(R.string.perm_step1_button)) }
                TextButton(onClick = { openAppSettings(context) }) { Text(stringResource(R.string.open_app_settings)) }
            }
        }
        SectionCard {
            Text(stringResource(R.string.perm_step2_title), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.perm_step2_text))
            if (p.background) {
                Text(done)
            } else {
                // Android 11+ shows the setting page itself for this request.
                Button(enabled = p.precise, onClick = { background.launch(Manifest.permission.ACCESS_BACKGROUND_LOCATION) }) {
                    Text(stringResource(R.string.perm_step2_button))
                }
                TextButton(onClick = { openAppSettings(context) }) { Text(stringResource(R.string.open_app_settings)) }
            }
        }
        SectionCard {
            Text(stringResource(R.string.perm_step3_title), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.perm_step3_text))
            if (p.batteryExempt) {
                Text(done)
            } else {
                Button(onClick = { context.startActivity(batteryExemptionIntent(context.packageName)) }) {
                    Text(stringResource(R.string.perm_step3_button))
                }
            }
        }
    }
}

// The user's own phone, and Motorola stops background apps (design D3).
@SuppressLint("BatteryLife")
private fun batteryExemptionIntent(pkg: String) =
    Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$pkg"))
