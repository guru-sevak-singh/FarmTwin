package farm.farmtwin.app.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * What the planning screens show (design D4): the server's last answer from the cache, with
 * the queue's unfinished edits laid over it and marked. Areas, shares and current status are
 * only ever the server's.
 */
object PlanningView {
    /** An edit not reflected in the cached data yet: WAITING, BLOCKED, REFUSED, or DONE but not re-read. */
    data class Pending(val seq: Long, val state: String, val errorJson: String?)

    data class Farm(
        val exists: Boolean,
        val name: String?,
        val timezone: String,
        val boundaryRing: List<LatLon>,
        val boundaryVersion: Int?,
        val area: Map<String, Double>,
        val asOfMs: Long?,
        val pending: List<Pending>,
    )

    data class Boundary(val id: String, val version: Int, val createdAt: String, val walkId: String, val area: Map<String, Double>)

    data class Plan(
        val id: String,
        val name: String,
        val year: String,
        val season: String,
        val startDate: String?,
        val endDate: String?,
        val archived: Boolean,
        val sourcePlanId: String?,
        val farmArea: Map<String, Double> = emptyMap(),
        val sections: List<Section> = emptyList(),
        val asOfMs: Long? = null,
        /** Edits to this plan itself (create, copy, changes) not reflected yet. */
        val pending: List<Pending> = emptyList(),
    )

    data class Section(
        val id: String,
        val planId: String,
        val name: String?,
        val crop: String,
        val purpose: String,
        val removed: Boolean,
        val ring: List<LatLon>,
        val walkId: String?,
        val area: Map<String, Double>,
        val sharePct: Double?,
        val status: String?,
        val statusAt: String?,
        val pending: List<Pending> = emptyList(),
    )

    data class Event(
        val id: String,
        val kind: String,
        val status: String?,
        val retracts: String?,
        val happenedAt: String?,
        val enteredAt: String?,
        val note: String?,
        val retracted: Boolean,
        val pending: Pending? = null,
    )

    private val json = Json { ignoreUnknownKeys = true }

    /** Rows whose effect the cache [fetchedAtMs] can't include yet. */
    fun unreflected(rows: List<OutboxEntity>, fetchedAtMs: Long?): List<OutboxEntity> = rows.filter {
        when (it.state) {
            OutboxEntity.STATE_DISCARDED -> false
            OutboxEntity.STATE_DONE -> fetchedAtMs == null || (it.doneAtMs ?: 0) > fetchedAtMs
            else -> true
        }
    }

    private fun OutboxEntity.pending() = Pending(seq, state, lastErrorJson)
    private fun OutboxEntity.body(): JsonObject? = bodyJson?.let { runCatching { json.parseToJsonElement(it).jsonObject }.getOrNull() }

    fun farm(cache: CacheEntity?, rows: List<OutboxEntity>): Farm {
        val o = cache?.json?.let { runCatching { json.parseToJsonElement(it).jsonObject }.getOrNull() }
        val exists = o != null && o["no_farm"] == null
        val mine = unreflected(rows, cache?.fetchedAtMs).filter { it.target == "farm" }
        val rename = mine.lastOrNull { it.kind == OutboxEntity.KIND_FARM }?.body()
        val b = o?.get("boundary")?.takeIf { it !is JsonNull }?.jsonObject
        return Farm(
            exists = exists || rename != null,
            name = rename?.str("name") ?: o?.str("name"),
            timezone = rename?.str("timezone") ?: o?.str("timezone") ?: FarmTime.DEFAULT_ZONE,
            boundaryRing = b?.get("polygon")?.jsonObject?.let(WalkResult::outerRing).orEmpty(),
            boundaryVersion = b?.get("version")?.jsonPrimitive?.intOrNull,
            area = b?.area().orEmpty(),
            asOfMs = cache?.fetchedAtMs,
            pending = mine.map { it.pending() },
        )
    }

    fun boundaries(cache: CacheEntity?): List<Boundary> = parse(cache) { o ->
        o["boundaries"]!!.jsonArray.map { e ->
            val b = e.jsonObject
            Boundary(b.str("id")!!, b["version"]!!.jsonPrimitive.intOrNull ?: 0, b.str("created_at").orEmpty(), b.str("walk_id").orEmpty(), b.area())
        }
    }.orEmpty()

    /** Every plan: the cached list, plus plans created or copied on the phone, with edits applied. */
    fun plans(cache: CacheEntity?, rows: List<OutboxEntity>): List<Plan> {
        val cached = parse(cache) { o -> o["plans"]!!.jsonArray.map { plan(it.jsonObject) } }.orEmpty()
        return overlayPlans(cached, unreflected(rows, cache?.fetchedAtMs))
    }

    private fun overlayPlans(cached: List<Plan>, rows: List<OutboxEntity>): List<Plan> {
        val known = cached.map { it.id }.toSet()
        val created = rows.filter {
            (it.kind == OutboxEntity.KIND_PLAN_CREATE || it.kind == OutboxEntity.KIND_PLAN_COPY) && it.creates !in known
        }.mapNotNull { r -> r.body()?.let { plan(it).copy(sourcePlanId = sourceOf(r)) } }
        return (created.reversed() + cached).map { p -> applyPlanEdits(p, rows) }
    }

    private fun sourceOf(r: OutboxEntity): String? =
        if (r.kind == OutboxEntity.KIND_PLAN_COPY) r.path.removePrefix("/api/plans/").removeSuffix("/copy") else null

    private fun applyPlanEdits(p: Plan, rows: List<OutboxEntity>): Plan {
        var out = p
        val mine = rows.filter { it.target == p.id && it.kind in PLAN_KINDS }
        for (r in mine.filter { it.kind == OutboxEntity.KIND_PLAN_EDIT }) {
            val b = r.body() ?: continue
            out = out.copy(
                name = b.str("name") ?: out.name,
                year = b.str("agricultural_year") ?: out.year,
                season = b.str("season_type") ?: out.season,
                startDate = if ("start_date" in b) b.str("start_date") else out.startDate,
                endDate = if ("end_date" in b) b.str("end_date") else out.endDate,
                archived = b["archived"]?.jsonPrimitive?.booleanOrNull ?: out.archived,
            )
        }
        return out.copy(pending = out.pending + mine.map { it.pending() })
    }

    /** One plan with its sections: the cached plan (or the list entry, or the queued create). */
    fun plan(
        id: String,
        planCache: CacheEntity?,
        listCache: CacheEntity?,
        rows: List<OutboxEntity>,
        walks: Map<String, WalkEntity>,
        // for a copy not on the server yet: the source plan, whose sections it will get
        sourceCache: CacheEntity? = null,
    ): Plan? {
        val cachedPlan = parse(planCache) { plan(it) }
        val fetched = planCache?.fetchedAtMs ?: listCache?.fetchedAtMs
        val open = unreflected(rows, fetched)
        val base = cachedPlan ?: plans(listCache, rows).firstOrNull { it.id == id }?.copy(pending = emptyList())
            ?: return null
        val copied = if (cachedPlan == null) copiedSections(id, sourceCache) else null
        val withEdits = overlayPlans(listOf(if (copied != null) base.copy(sections = copied) else base), open).first()
        val sections = overlaySections(withEdits.sections, id, open, walks)
        return withEdits.copy(sections = sections, asOfMs = fetched)
    }

    /** A copy gets each non-removed source section, under uuid5(copy, source section) (backend D6). */
    private fun copiedSections(copyId: String, sourceCache: CacheEntity?): List<Section>? =
        parse(sourceCache) { plan(it) }?.sections?.filter { !it.removed }?.map {
            it.copy(id = Uuid5.copiedSection(copyId, it.id), planId = copyId, status = null, statusAt = null, sharePct = it.sharePct)
        }

    private fun overlaySections(cached: List<Section>, planId: String, rows: List<OutboxEntity>, walks: Map<String, WalkEntity>): List<Section> {
        val known = cached.map { it.id }.toSet()
        val added = rows.filter { it.kind == OutboxEntity.KIND_SECTION_ADD && it.target == planId && it.creates !in known }
            .mapNotNull { r ->
                val b = r.body() ?: return@mapNotNull null
                val walkId = b.str("walk_id")
                Section(
                    id = r.creates!!, planId = planId, name = b.str("name"), crop = b.str("crop").orEmpty(),
                    purpose = b.str("purpose").orEmpty(), removed = false,
                    // the walk's shape from its own result, until the server has the section
                    ring = walkId?.let { walks[it] }?.let { WalkResult.parse(it.resultJson)?.ring }.orEmpty(),
                    walkId = walkId, area = emptyMap(), sharePct = null, status = null, statusAt = null,
                    pending = listOf(r.pending()),
                )
            }
        return (cached + added).map { s ->
            var out = s
            val mine = rows.filter { it.target == s.id }
            for (r in mine) {
                val b = r.body()
                when (r.kind) {
                    OutboxEntity.KIND_SECTION_EDIT -> if (b != null) {
                        out = out.copy(
                            name = if ("name" in b) b.str("name") else out.name,
                            crop = b.str("crop") ?: out.crop,
                            purpose = b.str("purpose") ?: out.purpose,
                        )
                    }
                    OutboxEntity.KIND_SECTION_REMOVE -> out = out.copy(removed = true)
                    OutboxEntity.KIND_SECTION_BOUNDARY -> {
                        val ring = b?.str("walk_id")?.let { walks[it] }?.let { WalkResult.parse(it.resultJson)?.ring }
                        if (ring != null) out = out.copy(ring = ring)
                    }
                    OutboxEntity.KIND_EVENT -> if (b != null && b["retracts"] == null) {
                        // the latest event entered on the phone, until the server says otherwise
                        out = out.copy(status = b.str("status"), statusAt = b.str("happened_at"))
                    }
                }
            }
            out.copy(pending = out.pending + mine.filter { it.kind != OutboxEntity.KIND_SECTION_ADD }.map { it.pending() })
        }
    }

    /** A section's status history: the cached one plus events queued on the phone. */
    fun events(sectionId: String, cache: CacheEntity?, rows: List<OutboxEntity>): List<Event> {
        val cached = parse(cache) { o ->
            o["events"]!!.jsonArray.map { e ->
                val v = e.jsonObject
                Event(
                    id = v.str("id")!!, kind = v.str("kind") ?: "status", status = v.str("status"),
                    retracts = v.str("retracts"), happenedAt = v.str("happened_at"), enteredAt = v.str("entered_at"),
                    note = v.str("note"), retracted = v["retracted"]?.jsonPrimitive?.booleanOrNull ?: false,
                )
            }
        }.orEmpty()
        val known = cached.map { it.id }.toSet()
        val queued = unreflected(rows, cache?.fetchedAtMs)
            .filter { it.kind == OutboxEntity.KIND_EVENT && it.target == sectionId && it.creates !in known }
            .mapNotNull { r ->
                val b = r.body() ?: return@mapNotNull null
                Event(
                    id = r.creates!!, kind = if (b["retracts"] != null && b["retracts"] !is JsonNull) "retract" else "status",
                    status = b.str("status"), retracts = b.str("retracts"),
                    happenedAt = b.str("happened_at") ?: b.str("entered_at"), enteredAt = b.str("entered_at"),
                    note = b.str("note"), retracted = false, pending = r.pending(),
                )
            }
        val retractedByQueue = queued.mapNotNull { it.retracts }.toSet()
        return (cached + queued)
            .map { if (it.id in retractedByQueue) it.copy(retracted = true) else it }
            .sortedWith(compareBy<Event>({ it.happenedAt }, { it.enteredAt }))
    }

    private fun plan(o: JsonObject) = Plan(
        id = o.str("id")!!,
        name = o.str("name").orEmpty(),
        year = o.str("agricultural_year").orEmpty(),
        season = o.str("season_type").orEmpty(),
        startDate = o.str("start_date"),
        endDate = o.str("end_date"),
        archived = o["archived"]?.jsonPrimitive?.booleanOrNull ?: false,
        sourcePlanId = o.str("source_plan_id"),
        farmArea = (o["farm_area"] as? JsonObject)?.let(::areaOf).orEmpty(),
        sections = (o["sections"]?.takeIf { it !is JsonNull })?.jsonArray?.map { section(it.jsonObject) }.orEmpty(),
    )

    private fun section(o: JsonObject): Section {
        val b = o["boundary"]?.jsonObject
        val st = o["current_status"]?.takeIf { it !is JsonNull }?.jsonObject
        return Section(
            id = o.str("id")!!, planId = o.str("plan_id").orEmpty(), name = o.str("name"),
            crop = o.str("crop").orEmpty(), purpose = o.str("purpose").orEmpty(),
            removed = o.str("removed_at") != null,
            ring = b?.get("polygon")?.jsonObject?.let(WalkResult::outerRing).orEmpty(),
            walkId = b?.str("walk_id"), area = o.area(),
            sharePct = o["share_of_farm_pct"]?.jsonPrimitive?.doubleOrNull,
            status = st?.str("status"), statusAt = st?.str("happened_at"),
        )
    }

    private fun JsonObject.area(): Map<String, Double> = (this["area"] as? JsonObject)?.let(::areaOf).orEmpty()

    private fun areaOf(a: JsonObject): Map<String, Double> =
        a.mapNotNull { (k, v) -> (v as? kotlinx.serialization.json.JsonPrimitive)?.doubleOrNull?.let { k to it } }.toMap()

    private fun JsonObject.str(key: String): String? = (this[key] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull

    private fun <T> parse(cache: CacheEntity?, read: (JsonObject) -> T): T? =
        cache?.json?.let { text -> runCatching { read(json.parseToJsonElement(text).jsonObject) }.getOrNull() }

    private val PLAN_KINDS = setOf(OutboxEntity.KIND_PLAN_CREATE, OutboxEntity.KIND_PLAN_COPY, OutboxEntity.KIND_PLAN_EDIT)
}

/** Spec phone-planning: planning screens need a saved admin token. */
object PlanningAccess {
    /** Shown while an admin token is saved (a rejected one still shows them, with its warning). */
    fun visible(s: Settings): Boolean = s.adminTokenStatus != TokenStatus.NONE

    /** Finished walks: the ones that can become a boundary or a section. Unused ones first;
     *  a used one can be picked again (the server lets one walk be the farm boundary and a
     *  section, so a single walk can test everything). */
    fun usableWalks(walks: List<WalkWithCounts>): List<WalkWithCounts> =
        walks.filter { it.state == WalkEntity.STATE_FINISHED }.sortedBy { it.usedFor != null }
}
