package farm.farmtwin.app.ui

import android.os.SystemClock
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import farm.farmtwin.app.AppContainer
import farm.farmtwin.app.R
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.Settings
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.recording.LiveStatus
import farm.farmtwin.app.recording.PermissionState
import farm.farmtwin.app.recording.Permissions
import farm.farmtwin.app.recording.StartBlock
import farm.farmtwin.app.setup.TokenChecker
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.ZoneId

data class HomeUi(
    val settings: Settings = Settings(),
    val live: LiveStatus = LiveStatus(),
    val unsent: Int = 0,
    val today: Int = 0,
    val rejected: Int = 0,
    val conflicts: Int = 0,
)

class HomeViewModel(private val c: AppContainer) : ViewModel() {
    @OptIn(ExperimentalCoroutinesApi::class)
    private val today: Flow<Int> = flow {
        while (true) {
            emit(LocalDate.now().atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli())
            delay(60_000)
        }
    }.distinctUntilChanged().flatMapLatest { c.db.pointDao().countRecordedSince(it) }

    val problemList = c.db.pointDao().problemPoints()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val problems = c.db.pointDao().problemPoints().map { list ->
        list.count { it.state == PointEntity.STATE_REJECTED } to list.count { it.state == PointEntity.STATE_CONFLICT }
    }

    val ui = combine(c.settings.flow, c.live.flow, c.db.pointDao().unsentCount(), today, problems) { s, live, unsent, t, p ->
        HomeUi(s, live, unsent, t, p.first, p.second)
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), HomeUi())

    fun start(onBlocked: (StartBlock) -> Unit) = viewModelScope.launch { c.recording.start()?.let(onBlocked) }
    fun stop() = viewModelScope.launch { c.recording.stop() }
    fun syncNow() = c.appScope.launch { c.syncEngine.runOnce(force = true) }

    companion object {
        fun factory(c: AppContainer) = viewModelFactory { initializer { HomeViewModel(c) } }
    }
}

@Composable
fun HomeScreen(
    container: AppContainer,
    openSetup: () -> Unit,
    openPermissions: () -> Unit,
    openSyncDetails: () -> Unit,
    openWalk: (String) -> Unit,
    openWalks: () -> Unit,
    openFarm: () -> Unit,
    openPlans: () -> Unit,
    openQueue: () -> Unit,
) {
    val vm: HomeViewModel = viewModel(factory = HomeViewModel.factory(container))
    val ui by vm.ui.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var perms by remember { mutableStateOf(Permissions.state(context)) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { perms = Permissions.state(context) }
    var blockMessage by remember { mutableStateOf<StartBlock?>(null) }
    val scope = rememberCoroutineScope()

    ScreenScaffold(
        title = stringResource(R.string.app_name),
        actions = { TextButton(onClick = openSetup) { Text(stringResource(R.string.open_setup)) } },
    ) {
        Warnings(ui.settings, perms, openSetup, openPermissions, vm::syncNow)

        SectionCard {
            Text(stringResource(R.string.recording_title), style = MaterialTheme.typography.titleMedium)
            val hasToken = ui.settings.deviceTokenStatus != TokenStatus.NONE
            if (ui.settings.shouldRecord || ui.live.running) {
                Button(onClick = { vm.stop() }) { Text(stringResource(R.string.stop_recording)) }
            } else {
                Button(
                    enabled = hasToken,
                    onClick = {
                        blockMessage = null
                        vm.start { block ->
                            blockMessage = block
                            if (block == StartBlock.NO_PRECISE_LOCATION) openPermissions()
                        }
                    },
                ) { Text(stringResource(R.string.start_recording)) }
                if (!hasToken) {
                    Text(stringResource(R.string.need_token_to_record))
                    TextButton(onClick = openSetup) { Text(stringResource(R.string.open_setup)) }
                }
            }
            when (blockMessage) {
                StartBlock.LOCATION_OFF -> WarningCard(
                    stringResource(R.string.warn_location_off),
                    stringResource(R.string.open_location_settings),
                ) { openLocationSettings(context) }
                StartBlock.NO_PRECISE_LOCATION -> WarningCard(stringResource(R.string.warn_precise_needed))
                StartBlock.NO_DEVICE_TOKEN -> WarningCard(stringResource(R.string.need_token_to_record))
                null -> Unit
            }
            RecordingStatus(ui)
        }

        WalksCard(container, openWalk, openWalks, openSetup)
        PlanningCard(container, openFarm, openPlans, openQueue)

        SectionCard {
            Text(stringResource(R.string.sync_title), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.unsent_points, ui.unsent))
            Text(
                ui.settings.lastUploadAtMs?.let { stringResource(R.string.last_upload, localDateTime(it)) }
                    ?: stringResource(R.string.last_upload_never),
            )
            Text(stringResource(R.string.server_state, serverStateText(ui.settings.serverState)))
            if (ui.rejected + ui.conflicts > 0) Text(stringResource(R.string.problem_points, ui.rejected, ui.conflicts))
            Row {
                OutlinedButton(onClick = { scope.launch { vm.syncNow() } }) { Text(stringResource(R.string.sync_now)) }
                Spacer(Modifier.width(8.dp))
                TextButton(onClick = openSyncDetails) { Text(stringResource(R.string.open_sync_details)) }
            }
        }
        TextButton(onClick = openPermissions, modifier = Modifier.fillMaxWidth()) {
            Text(stringResource(R.string.open_permissions))
        }
    }
}

@Composable
private fun RecordingStatus(ui: HomeUi) {
    val now by produceState(SystemClock.elapsedRealtime()) {
        while (true) {
            value = SystemClock.elapsedRealtime()
            delay(1_000)
        }
    }
    if (!ui.live.running) {
        Text(stringResource(R.string.recording_off))
    } else if (!ui.live.gpsProviderEnabled) {
        Text(stringResource(R.string.gps_provider_off), color = MaterialTheme.colorScheme.error)
    } else if (ui.live.lastFixElapsedMs == null) {
        Text(stringResource(R.string.waiting_for_gps))
    } else {
        val ago = ((now - ui.live.lastFixElapsedMs) / 1000).coerceAtLeast(0).toInt()
        Text(stringResource(R.string.last_fix, ago))
        Text(
            ui.live.lastAccuracyM?.let { stringResource(R.string.last_accuracy, "%.1f".format(it)) }
                ?: stringResource(R.string.accuracy_unknown),
        )
    }
    Text(stringResource(R.string.points_today, ui.today))
}

@Composable
private fun Warnings(
    s: Settings,
    p: PermissionState,
    openSetup: () -> Unit,
    openPermissions: () -> Unit,
    syncNow: () -> Unit,
) {
    val context = LocalContext.current
    val fix = stringResource(R.string.fix_it)
    if (s.deviceTokenStatus == TokenStatus.REJECTED) {
        WarningCard(stringResource(R.string.warn_device_token_rejected), stringResource(R.string.open_setup), openSetup)
    }
    if (s.uploadPaused) {
        WarningCard(
            stringResource(R.string.warn_uploads_paused, s.pauseErrorCode.orEmpty(), asSentence(s.pauseMessage)),
            stringResource(R.string.sync_now),
            syncNow,
        )
    }
    if (!p.precise) WarningCard(stringResource(R.string.warn_precise_needed), fix, openPermissions)
    if (!p.locationOn) {
        WarningCard(stringResource(R.string.warn_location_off), stringResource(R.string.open_location_settings)) {
            openLocationSettings(context)
        }
    }
    if (p.precise && !p.background) WarningCard(stringResource(R.string.warn_no_background), fix, openPermissions)
    if (!p.notifications) WarningCard(stringResource(R.string.warn_notifications), fix, openPermissions)
    if (!p.batteryExempt) WarningCard(stringResource(R.string.warn_battery), fix, openPermissions)
    TokenChecker.clockWarningOffset(s.clockOffsetMs)?.let { offset ->
        val d = durationText(offset)
        WarningCard(
            if (offset > 0) stringResource(R.string.warn_clock_ahead, d) else stringResource(R.string.warn_clock_behind, d),
        )
    }
}

/** The server's message ends without a full stop sometimes; the warning text follows it. */
internal fun asSentence(message: String?): String {
    val m = message?.trim().orEmpty()
    return if (m.isEmpty() || m.last() in ".!?") m else "$m."
}

@Composable
private fun serverStateText(state: ServerState): String = stringResource(
    when (state) {
        ServerState.UNKNOWN -> R.string.server_unknown
        ServerState.REACHABLE -> R.string.server_reachable
        ServerState.WAKING -> R.string.server_waking
        ServerState.UNREACHABLE -> R.string.server_unreachable
        ServerState.TOKEN_REJECTED -> R.string.server_token_rejected
    },
)
