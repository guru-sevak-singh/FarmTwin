@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package farm.farmtwin.app.ui


import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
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
import farm.farmtwin.app.data.CacheEntity
import farm.farmtwin.app.data.FarmTime
import farm.farmtwin.app.data.OutboxEntity
import farm.farmtwin.app.data.PlanFields
import farm.farmtwin.app.data.PlanProblem
import farm.farmtwin.app.data.PlanningAccess
import farm.farmtwin.app.data.PlanningView
import farm.farmtwin.app.data.Statuses
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.data.WalkResult
import farm.farmtwin.app.data.WalkWithCounts
import farm.farmtwin.app.sync.CacheKeys
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** Everything the planning screens read (design D4): caches, the queue and the walks. */
class PlanningViewModel(val c: AppContainer) : ViewModel() {
    private fun <T> Flow<T>.state(initial: T): StateFlow<T> =
        stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), initial)

    val visible = c.settings.flow.map { PlanningAccess.visible(it) }.state(false)
    val rows = c.db.outboxDao().openFlow().state(emptyList())
    val walks = c.db.walkDao().all().state(emptyList())
    val waitingCount = c.db.outboxDao().waitingCountFlow().state(0)
    val problemCount = c.db.outboxDao().problemCountFlow().state(0)

    private val flows = mutableMapOf<String, StateFlow<CacheEntity?>>()
    fun cache(key: String): StateFlow<CacheEntity?> = flows.getOrPut(key) { c.db.cacheDao().observe(key).state(null) }

    /** Read [keys] from the server now (a screen being opened); the cached copy shows meanwhile. */
    fun refresh(vararg keys: String) = c.appScope.launch { keys.forEach { c.cacheRefresh.refresh(it) } }

    fun syncNow() = c.appScope.launch { c.syncEngine.runOnce(force = true) }

    /** Run a planner action, then try to send it at once. */
    fun act(block: suspend () -> Unit) = viewModelScope.launch {
        block()
        syncNow()
    }

    companion object {
        fun factory(c: AppContainer) = viewModelFactory { initializer { PlanningViewModel(c) } }
    }
}

@Composable
private fun planningVm(c: AppContainer): PlanningViewModel = viewModel(factory = PlanningViewModel.factory(c))

/** On Home, only with an admin token (spec: planning screens need a working admin token). */
@Composable
fun PlanningCard(container: AppContainer, openFarm: () -> Unit, openPlans: () -> Unit, openQueue: () -> Unit) {
    val vm = planningVm(container)
    val visible by vm.visible.collectAsStateWithLifecycle()
    val waiting by vm.waitingCount.collectAsStateWithLifecycle()
    val problems by vm.problemCount.collectAsStateWithLifecycle()
    if (!visible) return
    SectionCard {
        Text(stringResource(R.string.planning_title), style = MaterialTheme.typography.titleMedium)
        Text(stringResource(R.string.planning_card_text))
        if (problems > 0) WarningCard(stringResource(R.string.queue_problems, problems), stringResource(R.string.open_queue, waiting + problems), openQueue)
        FlowRow {
            TextButton(onClick = openFarm) { Text(stringResource(R.string.open_farm)) }
            TextButton(onClick = openPlans) { Text(stringResource(R.string.open_plans)) }
            TextButton(onClick = openQueue) { Text(stringResource(R.string.open_queue, waiting)) }
        }
    }
}

// --- shared bits ---------------------------------------------------------------------------

@Composable
private fun AsOf(cache: CacheEntity?, onRefresh: () -> Unit) = Row(verticalAlignment = Alignment.CenterVertically) {
    Text(
        cache?.let { stringResource(R.string.as_of, localDateTime(it.fetchedAtMs)) } ?: stringResource(R.string.never_read),
        style = MaterialTheme.typography.bodySmall,
        modifier = Modifier.weight(1f),
    )
    TextButton(onClick = onRefresh) { Text(stringResource(R.string.refresh)) }
}

/** The mark on something not on the server yet: waiting, sent, blocked or refused, with the reason. */
@Composable
fun PendingMarks(pending: List<PlanningView.Pending>, names: Map<String, String> = emptyMap()) {
    pending.forEach { p ->
        val text = when (p.state) {
            OutboxEntity.STATE_WAITING -> stringResource(R.string.pending_waiting)
            OutboxEntity.STATE_DONE -> stringResource(R.string.pending_done)
            OutboxEntity.STATE_BLOCKED -> stringResource(R.string.pending_blocked, reason(p.errorJson, names))
            else -> stringResource(R.string.pending_refused, reason(p.errorJson, names))
        }
        Text(
            text,
            style = MaterialTheme.typography.bodySmall,
            color = if (p.state == OutboxEntity.STATE_BLOCKED || p.state == OutboxEntity.STATE_REFUSED) {
                MaterialTheme.colorScheme.error
            } else {
                MaterialTheme.colorScheme.secondary
            },
        )
    }
}

private val json = Json { ignoreUnknownKeys = true }

/** The server's refusal (or the phone's blocking reason) in words, with section names filled in. */
@Composable
fun reason(errorJson: String?, names: Map<String, String>): String {
    val o = errorJson?.let { runCatching { json.parseToJsonElement(it).jsonObject }.getOrNull() } ?: return "?"
    val code = o["error"]?.jsonPrimitive?.content
    return when (code) {
        "blocked" -> {
            val r = o["reason"]?.jsonPrimitive?.content.orEmpty()
            if (r.startsWith("walk_")) {
                stringResource(R.string.blocked_by_walk, r.removePrefix("walk_"))
            } else {
                stringResource(R.string.blocked_by_edit, r.substringAfterLast('_'))
            }
        }
        "section_overlap" -> {
            val template = stringResource(R.string.overlaps)
            o["overlaps"]?.jsonArray?.joinToString("; ") { e ->
                val ov = e.jsonObject
                val id = ov["section_id"]?.jsonPrimitive?.content.orEmpty()
                template.format(names[id] ?: id.take(8), number(ov["overlap_m2"]?.jsonPrimitive?.doubleOrNull, 0))
            } ?: o["message"]?.jsonPrimitive?.content.orEmpty()
        }
        "section_outside_farm" ->
            stringResource(R.string.outside_farm, number(o["area_outside_m2"]?.jsonPrimitive?.doubleOrNull, 0))
        else -> o["message"]?.jsonPrimitive?.content ?: code ?: "?"
    }
}

@Composable
private fun kindText(kind: String): String = stringResource(
    when (kind) {
        OutboxEntity.KIND_FARM -> R.string.kind_farm
        OutboxEntity.KIND_FARM_BOUNDARY -> R.string.kind_farm_boundary
        OutboxEntity.KIND_PLAN_CREATE -> R.string.kind_plan_create
        OutboxEntity.KIND_PLAN_COPY -> R.string.kind_plan_copy
        OutboxEntity.KIND_PLAN_EDIT -> R.string.kind_plan_edit
        OutboxEntity.KIND_SECTION_ADD -> R.string.kind_section_add
        OutboxEntity.KIND_SECTION_EDIT -> R.string.kind_section_edit
        OutboxEntity.KIND_SECTION_BOUNDARY -> R.string.kind_section_boundary
        OutboxEntity.KIND_SECTION_REMOVE -> R.string.kind_section_remove
        else -> R.string.kind_event
    },
)

@Composable
fun statusText(s: String?): String = when (s) {
    "planned" -> stringResource(R.string.status_planned)
    "land_preparation" -> stringResource(R.string.status_land_preparation)
    "sown" -> stringResource(R.string.status_sown)
    "growing" -> stringResource(R.string.status_growing)
    "harvesting" -> stringResource(R.string.status_harvesting)
    "harvested" -> stringResource(R.string.status_harvested)
    "fallow" -> stringResource(R.string.status_fallow)
    null -> stringResource(R.string.section_no_status)
    else -> s
}

@Composable
private fun purposeText(p: String): String = when (p) {
    "cash_crop" -> stringResource(R.string.purpose_cash_crop)
    "animal_fodder" -> stringResource(R.string.purpose_animal_fodder)
    "household_vegetables" -> stringResource(R.string.purpose_household_vegetables)
    else -> stringResource(R.string.purpose_other)
}

@Composable
private fun seasonText(s: String): String = when (s) {
    "rabi" -> stringResource(R.string.season_rabi)
    "kharif" -> stringResource(R.string.season_kharif)
    "zaid" -> stringResource(R.string.season_zaid)
    else -> stringResource(R.string.season_other)
}

/** A server time shown in the farm's time zone. */
fun farmTime(iso: String?, zone: String): String = iso?.let {
    runCatching {
        Instant.parse(it).atZone(ZoneId.of(zone)).format(DateTimeFormatter.ofPattern("d MMM yyyy, HH:mm"))
    }.getOrNull()
} ?: "?"

/** Finished walks to pick from, unused first (spec: walk used as a boundary or a section). */
@Composable
private fun WalkPicker(walks: List<WalkWithCounts>, onPick: (String) -> Unit) {
    val usable = PlanningAccess.usableWalks(walks)
    if (usable.isEmpty()) Text(stringResource(R.string.no_usable_walks))
    usable.forEach { w ->
        val acres = WalkResult.parse(w.resultJson)?.areas?.get("acres")
        OutlinedButton(onClick = { onPick(w.id) }, modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
            val choice = stringResource(R.string.walk_choice, localDateTime(w.startedAtMs), "${number(acres, 3)} ${stringResource(R.string.unit_acres)}")
            Text(w.usedFor?.let { "$choice\n" + stringResource(R.string.walk_state_used, it) } ?: choice)
        }
    }
}

@Composable
private fun ConfirmDialog(text: String, onConfirm: () -> Unit, onDismiss: () -> Unit) = AlertDialog(
    onDismissRequest = onDismiss,
    text = { Text(text) },
    confirmButton = { TextButton(onClick = { onConfirm(); onDismiss() }) { Text(stringResource(R.string.confirm)) } },
    dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.cancel)) } },
)

@Composable
private fun <T> Chips(options: List<T>, selected: T?, label: @Composable (T) -> String, onSelect: (T) -> Unit) = FlowRow {
    options.forEach { o ->
        FilterChip(selected = o == selected, onClick = { onSelect(o) }, label = { Text(label(o)) }, modifier = Modifier.padding(end = 6.dp))
    }
}

// --- Queue (task 3.4) ----------------------------------------------------------------------

@Composable
fun QueueScreen(container: AppContainer, onBack: () -> Unit) {
    val vm = planningVm(container)
    val rows by vm.rows.collectAsStateWithLifecycle()
    var confirm by remember { mutableStateOf<Pair<Long, Int>?>(null) }
    ScreenScaffold(title = stringResource(R.string.queue_title), onBack = onBack) {
        Button(onClick = { vm.syncNow() }) { Text(stringResource(R.string.sync_now)) }
        if (rows.isEmpty()) Text(stringResource(R.string.queue_empty), modifier = Modifier.padding(top = 12.dp))
        rows.forEach { r ->
            Column(modifier = Modifier.padding(vertical = 8.dp)) {
                Text(kindText(r.kind), style = MaterialTheme.typography.titleSmall)
                Text(localDateTime(r.createdAtMs), style = MaterialTheme.typography.bodySmall)
                PendingMarks(listOf(PlanningView.Pending(r.seq, r.state, r.lastErrorJson)))
                TextButton(onClick = {
                    vm.viewModelScope.launch { confirm = r.seq to vm.c.planner.discard(r.seq, confirm = false).size }
                }) { Text(stringResource(R.string.discard)) }
            }
            HorizontalDivider()
        }
    }
    confirm?.let { (seq, n) ->
        ConfirmDialog(
            text = if (n > 1) stringResource(R.string.discard_confirm, n - 1) else stringResource(R.string.discard_confirm_one),
            onConfirm = { vm.act { vm.c.planner.discard(seq) } },
            onDismiss = { confirm = null },
        )
    }
}

// --- Farm (task 4.1) -------------------------------------------------------------------------

@Composable
fun FarmScreen(container: AppContainer, onBack: () -> Unit) {
    val vm = planningVm(container)
    val farmCache by vm.cache(CacheKeys.FARM).collectAsStateWithLifecycle()
    val boundariesCache by vm.cache(CacheKeys.FARM_BOUNDARIES).collectAsStateWithLifecycle()
    val rows by vm.rows.collectAsStateWithLifecycle()
    val walks by vm.walks.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { vm.refresh(CacheKeys.FARM, CacheKeys.FARM_BOUNDARIES) }
    val farm = PlanningView.farm(farmCache, rows)
    var editing by remember { mutableStateOf(false) }
    var picking by remember { mutableStateOf(false) }

    ScreenScaffold(title = stringResource(R.string.farm_title), onBack = onBack) {
        AsOf(farmCache) { vm.refresh(CacheKeys.FARM, CacheKeys.FARM_BOUNDARIES) }
        if (!farm.exists && !editing) {
            Text(stringResource(R.string.farm_none))
            Button(onClick = { editing = true }) { Text(stringResource(R.string.open_farm)) }
        }
        if (farm.exists && !editing) {
            Text(farm.name.orEmpty(), style = MaterialTheme.typography.headlineSmall)
            Text("${stringResource(R.string.farm_timezone)}: ${farm.timezone}")
            PendingMarks(farm.pending)
            TextButton(onClick = { editing = true }) { Text(stringResource(R.string.save)) }
        }
        if (editing) {
            var name by remember { mutableStateOf(farm.name.orEmpty()) }
            var zone by remember { mutableStateOf(farm.timezone) }
            OutlinedTextField(name, { name = it }, label = { Text(stringResource(R.string.farm_name)) }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(zone, { zone = it }, label = { Text(stringResource(R.string.farm_timezone)) }, modifier = Modifier.fillMaxWidth())
            val zoneOk = runCatching { ZoneId.of(zone.trim()) }.isSuccess
            Row {
                Button(enabled = name.isNotBlank() && zoneOk, onClick = {
                    vm.act { vm.c.planner.setFarm(name, zone.trim()) }
                    editing = false
                }) { Text(stringResource(R.string.save)) }
                TextButton(onClick = { editing = false }) { Text(stringResource(R.string.cancel)) }
            }
        }

        Text(stringResource(R.string.farm_boundary), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 16.dp))
        val queuedWalk = rows.lastOrNull { it.kind == OutboxEntity.KIND_FARM_BOUNDARY }
            ?.bodyJson?.let { runCatching { json.parseToJsonElement(it).jsonObject["walk_id"]?.jsonPrimitive?.content }.getOrNull() }
        val ring = queuedWalk?.let { id -> walks.firstOrNull { it.id == id } }?.let { WalkResult.parse(it.resultJson)?.ring }
            ?: farm.boundaryRing
        if (ring.isEmpty()) {
            Text(stringResource(R.string.farm_no_boundary))
        } else {
            FarmMap(MapShapes(polygons = listOf(ring)))
            farm.boundaryVersion?.let { Text(stringResource(R.string.farm_boundary_version, it)) }
            if (farm.area.isNotEmpty()) AreaLines(farm.area)
        }
        if (farm.exists) {
            TextButton(onClick = { picking = !picking }) { Text(stringResource(R.string.use_walk_as_boundary)) }
            if (picking) {
                WalkPicker(walks) { id ->
                    vm.act { vm.c.planner.setFarmBoundary(id) }
                    picking = false
                }
            }
        }

        Text(stringResource(R.string.boundary_versions), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 16.dp))
        val versions = PlanningView.boundaries(boundariesCache)
        if (versions.isEmpty()) Text(stringResource(R.string.none_yet))
        versions.forEach { b ->
            Text("${stringResource(R.string.farm_boundary_version, b.version)} · ${farmTime(b.createdAt, farm.timezone)} · ${number(b.area["acres"], 3)} ${stringResource(R.string.unit_acres)}")
        }
    }
}

@Composable
private fun AreaLines(area: Map<String, Double>) {
    listOf("m2" to R.string.unit_m2, "hectares" to R.string.unit_hectares, "acres" to R.string.unit_acres, "killa" to R.string.unit_killa, "bigha" to R.string.unit_bigha)
        .forEach { (k, label) -> area[k]?.let { Text("${number(it, if (k == "m2") 1 else 4)} ${stringResource(label)}") } }
}

// --- Plans (task 4.2) ------------------------------------------------------------------------

@Composable
fun PlansScreen(container: AppContainer, openPlan: (String) -> Unit, onBack: () -> Unit) {
    val vm = planningVm(container)
    val listCache by vm.cache(CacheKeys.PLANS).collectAsStateWithLifecycle()
    val rows by vm.rows.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { vm.refresh(CacheKeys.PLANS) }
    var showArchived by remember { mutableStateOf(false) }
    var creating by remember { mutableStateOf(false) }
    ScreenScaffold(title = stringResource(R.string.plans_title), onBack = onBack) {
        AsOf(listCache) { vm.refresh(CacheKeys.PLANS) }
        if (creating) {
            PlanForm(initial = null, onSave = { f ->
                vm.act { openPlanAfter(vm.c.planner.createPlan(f), openPlan) }
                creating = false
            }, onCancel = { creating = false })
        } else {
            Button(onClick = { creating = true }) { Text(stringResource(R.string.new_plan)) }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(showArchived, { showArchived = it })
            Text(stringResource(R.string.show_archived))
        }
        val plans = PlanningView.plans(listCache, rows).filter { showArchived || !it.archived }
        if (plans.isEmpty()) Text(stringResource(R.string.none_yet))
        plans.forEach { p ->
            Column(modifier = Modifier.fillMaxWidth().clickable { openPlan(p.id) }.padding(vertical = 10.dp)) {
                Text(p.name, style = MaterialTheme.typography.titleSmall)
                Text("${p.year} · ${seasonText(p.season)}" + if (p.archived) " · ${stringResource(R.string.archived)}" else "")
                PendingMarks(p.pending)
            }
            HorizontalDivider()
        }
    }
}

private fun openPlanAfter(id: String, open: (String) -> Unit) {
    // the plan is in the queue now; opening it shows it as waiting
    android.os.Handler(android.os.Looper.getMainLooper()).post { open(id) }
}

/** Plan fields with checks (spec: `YYYY-YY` and calendar dates, end on or after start). */
@Composable
private fun PlanForm(initial: PlanningView.Plan?, onSave: (PlanFields) -> Unit, onCancel: () -> Unit) {
    var name by remember { mutableStateOf(initial?.name.orEmpty()) }
    var year by remember { mutableStateOf(initial?.year ?: PlanFields.yearOf(LocalDate.now())) }
    var season by remember { mutableStateOf(initial?.season ?: "rabi") }
    var start by remember { mutableStateOf(initial?.startDate?.let(LocalDate::parse)) }
    var end by remember { mutableStateOf(initial?.endDate?.let(LocalDate::parse)) }
    val fields = PlanFields(year.trim(), season, name, start, end)
    val problem = fields.problem()
    SectionCard {
        OutlinedTextField(name, { name = it }, label = { Text(stringResource(R.string.plan_name)) }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(year, { year = it }, label = { Text(stringResource(R.string.plan_year)) }, modifier = Modifier.fillMaxWidth())
        Text(stringResource(R.string.plan_season), modifier = Modifier.padding(top = 8.dp))
        Chips(PlanFields.SEASON_TYPES, season, { seasonText(it) }) { season = it }
        DateField(stringResource(R.string.plan_start), start) { start = it }
        DateField(stringResource(R.string.plan_end), end) { end = it }
        problem?.let {
            Text(
                stringResource(
                    when (it) {
                        PlanProblem.YEAR -> R.string.plan_problem_year
                        PlanProblem.NAME -> R.string.plan_problem_name
                        PlanProblem.DATES -> R.string.plan_problem_dates
                        PlanProblem.SEASON -> R.string.plan_problem_season
                    },
                ),
                color = MaterialTheme.colorScheme.error,
            )
        }
        Row {
            Button(enabled = problem == null, onClick = { onSave(fields) }) { Text(stringResource(R.string.save)) }
            TextButton(onClick = onCancel) { Text(stringResource(R.string.cancel)) }
        }
    }
}

/** A plain calendar date, picked on a calendar (no time, no time zone). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DateField(label: String, value: LocalDate?, onChange: (LocalDate?) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text("$label: ${value?.toString() ?: "-"}", modifier = Modifier.weight(1f))
        TextButton(onClick = { open = true }) { Text(stringResource(R.string.pick_date)) }
        if (value != null) TextButton(onClick = { onChange(null) }) { Text(stringResource(R.string.clear)) }
    }
    if (open) {
        // the picker works in UTC midnight milliseconds
        val state = rememberDatePickerState(initialSelectedDateMillis = value?.atStartOfDay(ZoneOffset.UTC)?.toInstant()?.toEpochMilli())
        DatePickerDialog(
            onDismissRequest = { open = false },
            confirmButton = {
                TextButton(onClick = {
                    state.selectedDateMillis?.let { onChange(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate()) }
                    open = false
                }) { Text(stringResource(R.string.confirm)) }
            },
            dismissButton = { TextButton(onClick = { open = false }) { Text(stringResource(R.string.cancel)) } },
        ) { DatePicker(state) }
    }
}

@Composable
fun PlanScreen(container: AppContainer, planId: String, openSection: (String, String) -> Unit, openPlan: (String) -> Unit, onBack: () -> Unit) {
    val vm = planningVm(container)
    val planCache by vm.cache(CacheKeys.plan(planId)).collectAsStateWithLifecycle()
    val listCache by vm.cache(CacheKeys.PLANS).collectAsStateWithLifecycle()
    val rows by vm.rows.collectAsStateWithLifecycle()
    val walks by vm.walks.collectAsStateWithLifecycle()
    val sourceId = rows.firstOrNull { it.kind == OutboxEntity.KIND_PLAN_COPY && it.creates == planId }
        ?.path?.removePrefix("/api/plans/")?.removeSuffix("/copy")
    val sourceCache by vm.cache(CacheKeys.plan(sourceId ?: "-")).collectAsStateWithLifecycle()
    LaunchedEffect(planId) { vm.refresh(CacheKeys.plan(planId)) }
    val walkMap = remember(walks) { walks.associate { it.id to it.toEntity() } }
    val plan = PlanningView.plan(planId, planCache, listCache, rows, walkMap, sourceCache)
    var mode by remember { mutableStateOf("") }

    ScreenScaffold(title = plan?.name ?: stringResource(R.string.plans_title), onBack = onBack) {
        if (plan == null) {
            Text(stringResource(R.string.never_read))
            return@ScreenScaffold
        }
        AsOf(planCache ?: listCache) { vm.refresh(CacheKeys.plan(planId)) }
        Text("${plan.year} · ${seasonText(plan.season)}" + if (plan.archived) " · ${stringResource(R.string.archived)}" else "")
        if (plan.startDate != null || plan.endDate != null) Text(stringResource(R.string.plan_dates, plan.startDate ?: "?", plan.endDate ?: "?"))
        if (plan.sourcePlanId != null) Text(stringResource(R.string.plan_copied_from), style = MaterialTheme.typography.bodySmall)
        plan.farmArea["acres"]?.let { Text(stringResource(R.string.plan_farm_area, number(it, 3))) }
        PendingMarks(plan.pending)
        FlowRow {
            TextButton(onClick = { mode = "edit" }) { Text(stringResource(R.string.edit_plan)) }
            TextButton(onClick = { mode = "copy" }) { Text(stringResource(R.string.copy_plan)) }
            TextButton(onClick = {
                vm.act { vm.c.planner.editPlan(planId, buildJsonObject { put("archived", !plan.archived) }) }
            }) { Text(stringResource(if (plan.archived) R.string.unarchive_plan else R.string.archive_plan)) }
        }
        when (mode) {
            "edit" -> PlanForm(plan, onSave = { f ->
                vm.act { vm.c.planner.editPlan(planId, planChanges(plan, f)) }
                mode = ""
            }, onCancel = { mode = "" })
            "copy" -> PlanForm(
                plan.copy(name = plan.name, startDate = null, endDate = null),
                onSave = { f ->
                    vm.act { openPlanAfter(vm.c.planner.copyPlan(planId, f), openPlan) }
                    mode = ""
                },
                onCancel = { mode = "" },
            )
        }

        val live = plan.sections.filter { !it.removed }
        Text(stringResource(R.string.sections_title), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 16.dp))
        if (live.any { it.ring.isNotEmpty() }) FarmMap(MapShapes(polygons = live.map { it.ring }.filter { it.isNotEmpty() }))
        val names = plan.sections.associate { it.id to (it.name ?: it.crop) }
        if (live.isEmpty()) Text(stringResource(R.string.none_yet))
        live.forEach { s ->
            Column(modifier = Modifier.fillMaxWidth().clickable { openSection(planId, s.id) }.padding(vertical = 10.dp)) {
                Text(s.name ?: stringResource(R.string.section_unnamed), style = MaterialTheme.typography.titleSmall)
                Text(
                    if (s.area.isNotEmpty()) {
                        stringResource(R.string.section_line, s.crop, number(s.area["acres"], 3), number(s.sharePct, 1))
                    } else {
                        stringResource(R.string.section_line_no_area, s.crop)
                    },
                )
                Text(stringResource(R.string.section_status, statusText(s.status)))
                PendingMarks(s.pending, names)
            }
            HorizontalDivider()
        }
        TextButton(onClick = { mode = if (mode == "add") "" else "add" }) { Text(stringResource(R.string.add_section)) }
        if (mode == "add") {
            var walkId by remember { mutableStateOf<String?>(null) }
            if (walkId == null) {
                WalkPicker(walks) { walkId = it }
            } else {
                SectionForm(null, onSave = { name, crop, purpose ->
                    val w = walkId!!
                    vm.act { vm.c.planner.addSection(planId, name, crop, purpose, w) }
                    mode = ""
                }, onCancel = { mode = "" })
            }
        }
    }
}

/** Only what changed, as the PATCH body. */
private fun planChanges(old: PlanningView.Plan, f: PlanFields): JsonObject = buildJsonObject {
    if (f.name.trim() != old.name) put("name", f.name.trim())
    if (f.agriculturalYear != old.year) put("agricultural_year", f.agriculturalYear)
    if (f.seasonType != old.season) put("season_type", f.seasonType)
    if (f.startDate?.toString() != old.startDate) put("start_date", f.startDate?.let { JsonPrimitive(it.toString()) } ?: JsonNull)
    if (f.endDate?.toString() != old.endDate) put("end_date", f.endDate?.let { JsonPrimitive(it.toString()) } ?: JsonNull)
}

private fun WalkWithCounts.toEntity() = WalkEntity(
    id = id, startedAtMs = startedAtMs, finishedAtMs = finishedAtMs, pointCount = pointCount,
    state = state, resultJson = resultJson, errorJson = errorJson, usedFor = usedFor,
)

// --- Sections (task 4.3) ---------------------------------------------------------------------

@Composable
private fun SectionForm(initial: PlanningView.Section?, onSave: (String?, String, String) -> Unit, onCancel: () -> Unit) {
    var name by remember { mutableStateOf(initial?.name.orEmpty()) }
    var crop by remember { mutableStateOf(initial?.crop.orEmpty()) }
    var purpose by remember { mutableStateOf(initial?.purpose ?: "cash_crop") }
    SectionCard {
        OutlinedTextField(name, { name = it }, label = { Text(stringResource(R.string.section_name)) }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(crop, { crop = it }, label = { Text(stringResource(R.string.section_crop)) }, modifier = Modifier.fillMaxWidth())
        Text(stringResource(R.string.section_purpose), modifier = Modifier.padding(top = 8.dp))
        Chips(Statuses.PURPOSES, purpose, { purposeText(it) }) { purpose = it }
        if (crop.isBlank()) Text(stringResource(R.string.crop_needed), color = MaterialTheme.colorScheme.error)
        Row {
            Button(enabled = crop.isNotBlank(), onClick = { onSave(name.ifBlank { null }, crop.trim(), purpose) }) {
                Text(stringResource(R.string.save))
            }
            TextButton(onClick = onCancel) { Text(stringResource(R.string.cancel)) }
        }
    }
}

@Composable
fun SectionScreen(container: AppContainer, planId: String, sectionId: String, onBack: () -> Unit) {
    val vm = planningVm(container)
    val planCache by vm.cache(CacheKeys.plan(planId)).collectAsStateWithLifecycle()
    val listCache by vm.cache(CacheKeys.PLANS).collectAsStateWithLifecycle()
    val eventsCache by vm.cache(CacheKeys.events(sectionId)).collectAsStateWithLifecycle()
    val farmCache by vm.cache(CacheKeys.FARM).collectAsStateWithLifecycle()
    val rows by vm.rows.collectAsStateWithLifecycle()
    val walks by vm.walks.collectAsStateWithLifecycle()
    LaunchedEffect(sectionId) { vm.refresh(CacheKeys.plan(planId), CacheKeys.events(sectionId)) }
    val walkMap = remember(walks) { walks.associate { it.id to it.toEntity() } }
    val plan = PlanningView.plan(planId, planCache, listCache, rows, walkMap)
    val section = plan?.sections?.firstOrNull { it.id == sectionId }
    val zone = PlanningView.farm(farmCache, rows).timezone
    var mode by remember { mutableStateOf("") }
    var retractId by remember { mutableStateOf<String?>(null) }

    ScreenScaffold(title = section?.name ?: stringResource(R.string.section_title), onBack = onBack) {
        if (section == null) {
            Text(stringResource(R.string.never_read))
            return@ScreenScaffold
        }
        val names = plan!!.sections.associate { it.id to (it.name ?: it.crop) }
        AsOf(planCache) { vm.refresh(CacheKeys.plan(planId), CacheKeys.events(sectionId)) }
        Text("${section.crop} · ${purposeText(section.purpose)}")
        if (section.removed) Text(stringResource(R.string.section_removed), color = MaterialTheme.colorScheme.error)
        if (section.ring.isNotEmpty()) FarmMap(MapShapes(polygons = listOf(section.ring)))
        if (section.area.isNotEmpty()) {
            AreaLines(section.area)
            section.sharePct?.let { Text("${number(it, 1)} %") }
        }
        Text(stringResource(R.string.section_status, statusText(section.status)), style = MaterialTheme.typography.titleMedium)
        PendingMarks(section.pending, names)
        if (!section.removed) {
            FlowRow {
                TextButton(onClick = { mode = "status" }) { Text(stringResource(R.string.record_status)) }
                TextButton(onClick = { mode = "edit" }) { Text(stringResource(R.string.edit_section)) }
                TextButton(onClick = { mode = "rewalk" }) { Text(stringResource(R.string.rewalk_section)) }
                TextButton(onClick = { mode = "remove" }) { Text(stringResource(R.string.remove_section)) }
            }
        }
        when (mode) {
            "status" -> StatusForm(zone, vm.c.clock.nowMs(), onSave = { status, at, note ->
                vm.act { vm.c.planner.recordEvent(planId, sectionId, status, at, note) }
                mode = ""
            }, onCancel = { mode = "" })
            "edit" -> SectionForm(section, onSave = { name, crop, purpose ->
                val changes = buildJsonObject {
                    if (name != section.name) put("name", name?.let(::JsonPrimitive) ?: JsonNull)
                    if (crop != section.crop) put("crop", crop)
                    if (purpose != section.purpose) put("purpose", purpose)
                }
                if (changes.isNotEmpty()) vm.act { vm.c.planner.editSection(planId, sectionId, changes) }
                mode = ""
            }, onCancel = { mode = "" })
            "rewalk" -> WalkPicker(walks) { w ->
                vm.act { vm.c.planner.rewalkSection(planId, sectionId, w) }
                mode = ""
            }
            "remove" -> ConfirmDialog(
                stringResource(R.string.remove_section_confirm),
                onConfirm = { vm.act { vm.c.planner.removeSection(planId, sectionId) } },
                onDismiss = { mode = "" },
            )
        }

        Text(stringResource(R.string.status_history), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 16.dp))
        Text(stringResource(R.string.times_in_zone, zone), style = MaterialTheme.typography.bodySmall)
        val events = PlanningView.events(sectionId, eventsCache, rows)
        if (events.isEmpty()) Text(stringResource(R.string.none_yet))
        events.reversed().forEach { e ->
            Column(modifier = Modifier.padding(vertical = 6.dp)) {
                val label = if (e.kind == "retract") stringResource(R.string.retract_event_line) else statusText(e.status)
                Text(
                    stringResource(R.string.event_line, label, farmTime(e.happenedAt, zone)) +
                        if (e.retracted) " (${stringResource(R.string.retracted)})" else "",
                    style = MaterialTheme.typography.bodyLarge,
                )
                e.note?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                e.pending?.let { PendingMarks(listOf(it), names) }
                if (e.kind == "status" && !e.retracted && !section.removed) {
                    TextButton(onClick = { retractId = e.id }) { Text(stringResource(R.string.retract)) }
                }
            }
            HorizontalDivider()
        }
    }
    retractId?.let { id ->
        ConfirmDialog(
            stringResource(R.string.retract) + "?",
            onConfirm = { vm.act { vm.c.planner.retractEvent(planId, sectionId, id) } },
            onDismiss = { retractId = null },
        )
    }
}

/** A status event: now, or backdated as a date and time in the farm's time zone (design D7). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun StatusForm(zone: String, nowMs: Long, onSave: (String, Instant, String?) -> Unit, onCancel: () -> Unit) {
    var status by remember { mutableStateOf("sown") }
    var local by remember { mutableStateOf<LocalDateTime?>(null) } // null = now
    var note by remember { mutableStateOf("") }
    var pickDate by remember { mutableStateOf(false) }
    var pickTime by remember { mutableStateOf<LocalDate?>(null) }
    val now = Instant.ofEpochMilli(nowMs)
    val at = local?.let { FarmTime.toInstant(it, zone) } ?: now
    val future = FarmTime.isFuture(at, now)
    SectionCard {
        Chips(Statuses.ALL, status, { statusText(it) }) { status = it }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                local?.let { stringResource(R.string.happened_earlier, it.format(DateTimeFormatter.ofPattern("d MMM yyyy, HH:mm"))) }
                    ?: stringResource(R.string.happened_now),
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = { pickDate = true }) { Text(stringResource(R.string.pick_time)) }
            if (local != null) TextButton(onClick = { local = null }) { Text(stringResource(R.string.happened_now)) }
        }
        Text(stringResource(R.string.times_in_zone, zone), style = MaterialTheme.typography.bodySmall)
        OutlinedTextField(note, { note = it }, label = { Text(stringResource(R.string.note)) }, modifier = Modifier.fillMaxWidth())
        if (future) Text(stringResource(R.string.future_not_allowed), color = MaterialTheme.colorScheme.error)
        Row {
            Button(enabled = !future, onClick = { onSave(status, at, note.ifBlank { null }) }) { Text(stringResource(R.string.save)) }
            Spacer(Modifier.width(8.dp))
            TextButton(onClick = onCancel) { Text(stringResource(R.string.cancel)) }
        }
    }
    if (pickDate) {
        val today = now.atZone(ZoneId.of(zone)).toLocalDate()
        val state = rememberDatePickerState(initialSelectedDateMillis = today.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
        DatePickerDialog(
            onDismissRequest = { pickDate = false },
            confirmButton = {
                TextButton(onClick = {
                    pickTime = state.selectedDateMillis?.let { Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate() }
                    pickDate = false
                }) { Text(stringResource(R.string.confirm)) }
            },
            dismissButton = { TextButton(onClick = { pickDate = false }) { Text(stringResource(R.string.cancel)) } },
        ) { DatePicker(state) }
    }
    pickTime?.let { day ->
        val t = rememberTimePickerState(initialHour = 9, initialMinute = 0, is24Hour = true)
        AlertDialog(
            onDismissRequest = { pickTime = null },
            text = { TimePicker(t) },
            confirmButton = {
                TextButton(onClick = {
                    local = LocalDateTime.of(day, LocalTime.of(t.hour, t.minute))
                    pickTime = null
                }) { Text(stringResource(R.string.confirm)) }
            },
            dismissButton = { TextButton(onClick = { pickTime = null }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}
