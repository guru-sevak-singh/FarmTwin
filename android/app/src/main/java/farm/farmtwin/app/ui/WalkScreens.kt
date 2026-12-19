package farm.farmtwin.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import farm.farmtwin.app.AppContainer
import farm.farmtwin.app.R
import farm.farmtwin.app.data.Geo
import farm.farmtwin.app.data.LatLon
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.data.WalkResult
import farm.farmtwin.app.data.WalkWithCounts
import farm.farmtwin.app.recording.StartBlock
import farm.farmtwin.app.recording.StartWalk
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class WalksViewModel(private val c: AppContainer) : ViewModel() {
    val walks = c.db.walkDao().all().stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val hasDeviceToken = c.settings.flow.map { it.deviceTokenStatus != TokenStatus.NONE }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), true)

    fun start(onResult: (StartWalk) -> Unit) = viewModelScope.launch { onResult(c.walks.start()) }

    companion object {
        fun factory(c: AppContainer) = viewModelFactory { initializer { WalksViewModel(c) } }
    }
}

class WalkViewModel(private val c: AppContainer, val walkId: String) : ViewModel() {
    val walk = c.db.walkDao().observe(walkId).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val path = c.db.walkDao().path(walkId).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())
    val live = c.live.flow

    fun finish() = viewModelScope.launch { c.walks.finish(walkId) }
    fun abandon() = viewModelScope.launch { c.walks.abandon(walkId) }
    fun syncNow() = c.appScope.launch { c.syncEngine.runOnce(force = true) }

    companion object {
        fun factory(c: AppContainer, id: String) = viewModelFactory { initializer { WalkViewModel(c, id) } }
    }
}

/** "Start walk", or a link back to the active one; on Home (spec phone-boundary-walk). */
@Composable
fun WalksCard(container: AppContainer, openWalk: (String) -> Unit, openWalks: () -> Unit, openSetup: () -> Unit) {
    val vm: WalksViewModel = viewModel(factory = WalksViewModel.factory(container))
    val walks by vm.walks.collectAsStateWithLifecycle()
    val hasToken by vm.hasDeviceToken.collectAsStateWithLifecycle()
    var block by remember { mutableStateOf<StartBlock?>(null) }
    val active = walks?.firstOrNull { it.state == WalkEntity.STATE_ACTIVE }
    SectionCard {
        Text(stringResource(R.string.walks_title), style = MaterialTheme.typography.titleMedium)
        Text(stringResource(R.string.walks_card_text))
        if (active != null) {
            Text(stringResource(R.string.walk_in_progress))
            Button(onClick = { openWalk(active.id) }) { Text(stringResource(R.string.open_walk)) }
        } else {
            StartWalkButton(vm, hasToken, openWalk, openSetup) { block = it }
        }
        block?.let { StartBlockText(it) }
        TextButton(onClick = openWalks) { Text(stringResource(R.string.open_walks)) }
    }
}

@Composable
private fun StartWalkButton(
    vm: WalksViewModel,
    hasToken: Boolean,
    openWalk: (String) -> Unit,
    openSetup: () -> Unit,
    onBlocked: (StartBlock?) -> Unit,
) {
    Button(
        enabled = hasToken,
        onClick = {
            onBlocked(null)
            vm.start { r ->
                when (r) {
                    is StartWalk.Started -> openWalk(r.walkId)
                    is StartWalk.AlreadyActive -> openWalk(r.walkId)
                    is StartWalk.Blocked -> onBlocked(r.block)
                    StartWalk.NoDeviceToken -> Unit
                }
            }
        },
    ) { Text(stringResource(R.string.start_walk)) }
    if (!hasToken) {
        Text(stringResource(R.string.need_token_to_walk))
        TextButton(onClick = openSetup) { Text(stringResource(R.string.open_setup)) }
    }
}

@Composable
private fun StartBlockText(block: StartBlock) = WarningCard(
    stringResource(
        when (block) {
            StartBlock.LOCATION_OFF -> R.string.warn_location_off
            StartBlock.NO_PRECISE_LOCATION -> R.string.warn_precise_needed
            StartBlock.NO_DEVICE_TOKEN -> R.string.need_token_to_walk
        },
    ),
)

/** Every walk, newest first, with its state, points, area and use (spec: Walk list). */
@Composable
fun WalksScreen(container: AppContainer, openWalk: (String) -> Unit, openSetup: () -> Unit, onBack: () -> Unit) {
    val vm: WalksViewModel = viewModel(factory = WalksViewModel.factory(container))
    val walks by vm.walks.collectAsStateWithLifecycle()
    val hasToken by vm.hasDeviceToken.collectAsStateWithLifecycle()
    var block by remember { mutableStateOf<StartBlock?>(null) }
    ScreenScaffold(title = stringResource(R.string.walks_title), onBack = onBack) {
        val list = walks ?: return@ScreenScaffold
        if (list.none { it.state == WalkEntity.STATE_ACTIVE }) {
            StartWalkButton(vm, hasToken, openWalk, openSetup) { block = it }
            block?.let { StartBlockText(it) }
        }
        if (list.isEmpty()) Text(stringResource(R.string.no_walks), modifier = Modifier.padding(top = 12.dp))
        list.forEach { w ->
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { openWalk(w.id) }
                    .padding(vertical = 12.dp),
            ) {
                androidx.compose.foundation.layout.Column {
                    Text(localDateTime(w.startedAtMs), style = MaterialTheme.typography.titleSmall)
                    Text(stateText(w))
                    Text(stringResource(R.string.walk_list_points, w.points))
                    WalkResult.parse(w.resultJson)?.let { r ->
                        Text(
                            stringResource(
                                R.string.walk_area_short,
                                number(r.areas["acres"], 3),
                                number(r.areas["m2"], 0),
                            ),
                        )
                    }
                }
            }
            HorizontalDivider()
        }
    }
}

@Composable
private fun stateText(w: WalkWithCounts): String = when (w.state) {
    WalkEntity.STATE_ACTIVE -> stringResource(R.string.walk_state_active)
    WalkEntity.STATE_WAITING -> stringResource(R.string.walk_state_waiting, w.pointCount ?: w.points)
    WalkEntity.STATE_FINISHED -> w.usedFor?.let { stringResource(R.string.walk_state_used, it) }
        ?: stringResource(R.string.walk_state_finished_unused)
    WalkEntity.STATE_REFUSED -> stringResource(R.string.walk_state_refused)
    WalkEntity.STATE_FAILED -> stringResource(R.string.walk_state_failed)
    else -> stringResource(R.string.walk_state_abandoned)
}

/** One walk: live while walking, then waiting, its result, or why it was refused. */
@Composable
fun WalkScreen(container: AppContainer, walkId: String, onBack: () -> Unit, startNew: () -> Unit) {
    val vm: WalkViewModel = viewModel(key = walkId, factory = WalkViewModel.factory(container, walkId))
    val walk by vm.walk.collectAsStateWithLifecycle()
    val path by vm.path.collectAsStateWithLifecycle()
    val live by vm.live.collectAsStateWithLifecycle()
    val w = walk
    ScreenScaffold(title = stringResource(R.string.walk_title), onBack = onBack) {
        if (w == null) return@ScreenScaffold
        val points = path.map { LatLon(it.lat, it.lon) }
        Text(stringResource(R.string.walk_started_at, localDateTime(w.startedAtMs)))
        Text(stateText(w), style = MaterialTheme.typography.titleMedium)
        when (w.state) {
            WalkEntity.STATE_ACTIVE -> {
                Text(stringResource(R.string.walk_reminder), modifier = Modifier.padding(vertical = 8.dp))
                FarmMap(MapShapes(path = points, markers = listOfNotNull(points.firstOrNull()), follow = true))
                Spacer(Modifier.padding(4.dp))
                Text(stringResource(R.string.walk_points, w.points))
                Text(
                    live.lastAccuracyM?.let { stringResource(R.string.walk_accuracy, number(it, 1)) }
                        ?: stringResource(R.string.walk_accuracy_unknown),
                )
                Text(
                    if (points.size >= 2) {
                        stringResource(R.string.walk_distance_to_start, number(Geo.distanceM(points.last(), points.first()), 1))
                    } else {
                        stringResource(R.string.walk_distance_unknown)
                    },
                )
                Row(modifier = Modifier.padding(top = 12.dp)) {
                    Button(onClick = { vm.finish() }) { Text(stringResource(R.string.finish_walk)) }
                    Spacer(Modifier.width(8.dp))
                    OutlinedButton(onClick = { vm.abandon() }) { Text(stringResource(R.string.abandon_walk)) }
                }
            }
            WalkEntity.STATE_WAITING -> {
                Text(
                    if (w.unsent > 0) {
                        stringResource(R.string.walk_state_waiting_unsent, w.unsent)
                    } else {
                        stringResource(R.string.walk_state_waiting_server)
                    },
                )
                FarmMap(MapShapes(path = points, markers = listOfNotNull(points.firstOrNull())))
                Row(modifier = Modifier.padding(top = 12.dp)) {
                    Button(onClick = { vm.syncNow() }) { Text(stringResource(R.string.sync_now)) }
                    Spacer(Modifier.width(8.dp))
                    OutlinedButton(onClick = { vm.abandon() }) { Text(stringResource(R.string.abandon_walk)) }
                }
            }
            WalkEntity.STATE_FINISHED -> FinishedWalk(w)
            WalkEntity.STATE_REFUSED -> RefusedWalk(w, points, startNew)
            WalkEntity.STATE_FAILED -> {
                val r = WalkResult.error(w.errorJson)
                Text(stringResource(R.string.walk_failed_reason, r?.message?.ifBlank { r.error } ?: "?"))
                Button(onClick = startNew, modifier = Modifier.padding(top = 12.dp)) {
                    Text(stringResource(R.string.start_new_walk))
                }
            }
            else -> Text(stringResource(R.string.walk_abandoned_text))
        }
    }
}

/** The server's polygon and areas in every unit it sent (spec: Finished walk result). */
@Composable
private fun FinishedWalk(w: WalkWithCounts) {
    val r = WalkResult.parse(w.resultJson) ?: return
    FarmMap(MapShapes(polygons = listOf(r.ring)))
    SectionCard {
        Text(stringResource(R.string.walk_result_area), style = MaterialTheme.typography.titleMedium)
        AREA_UNITS.forEach { (key, label) ->
            r.areas[key]?.let { v -> Text("${number(v, if (key == "m2") 1 else 4)} ${stringResource(label)}") }
        }
    }
    Text(stringResource(R.string.walk_result_points, r.total, r.clean, r.flagged))
}

@Composable
private fun RefusedWalk(w: WalkWithCounts, path: List<LatLon>, startNew: () -> Unit) {
    val r = WalkResult.error(w.errorJson)
    when (r?.error) {
        "walk_self_intersecting" -> {
            Text(stringResource(R.string.walk_refused_crossing), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.walk_refused_crossing_hint))
        }
        "walk_too_small" -> Text(stringResource(R.string.walk_refused_too_small), style = MaterialTheme.typography.titleMedium)
        else -> Unit
    }
    r?.message?.takeIf { it.isNotBlank() }?.let { Text(it, modifier = Modifier.padding(vertical = 4.dp)) }
    FarmMap(MapShapes(path = path, markers = listOfNotNull(r?.crossing)))
    Button(onClick = startNew, modifier = Modifier.padding(top = 12.dp)) { Text(stringResource(R.string.start_new_walk)) }
}

private val AREA_UNITS = listOf(
    "m2" to R.string.unit_m2,
    "hectares" to R.string.unit_hectares,
    "acres" to R.string.unit_acres,
    "killa" to R.string.unit_killa,
    "bigha" to R.string.unit_bigha,
)

fun number(v: Double?, decimals: Int): String = v?.let { "%.${decimals}f".format(it) } ?: "?"
