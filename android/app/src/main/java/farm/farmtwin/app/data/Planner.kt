package farm.farmtwin.app.data

import farm.farmtwin.app.Clock
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.UUID

/** Name-based UUIDs (RFC 4122 version 5), as Python's `uuid.uuid5`. */
object Uuid5 {
    fun of(namespace: UUID, name: String): UUID {
        val ns = ByteBuffer.allocate(16).putLong(namespace.mostSignificantBits).putLong(namespace.leastSignificantBits).array()
        val hash = MessageDigest.getInstance("SHA-1").digest(ns + name.toByteArray(Charsets.UTF_8))
        hash[6] = ((hash[6].toInt() and 0x0f) or 0x50).toByte() // version 5
        hash[8] = ((hash[8].toInt() and 0x3f) or 0x80).toByte() // RFC 4122 variant
        val b = ByteBuffer.wrap(hash, 0, 16)
        return UUID(b.long, b.long)
    }

    /** A copied plan's section ID (backend-farm-planning D6): uuid5(new plan, old section). */
    fun copiedSection(newPlanId: String, sourceSectionId: String): String =
        of(UUID.fromString(newPlanId), sourceSectionId).toString()
}

/** The values the farmer enters for a plan (spec phone-planning: plan dates). */
data class PlanFields(
    val agriculturalYear: String,
    val seasonType: String,
    val name: String,
    val startDate: LocalDate?,
    val endDate: LocalDate?,
) {
    /** A problem with these fields, or null. The server checks again; this is for the form. */
    fun problem(): PlanProblem? = when {
        !validYear(agriculturalYear) -> PlanProblem.YEAR
        seasonType !in SEASON_TYPES -> PlanProblem.SEASON
        name.isBlank() -> PlanProblem.NAME
        startDate != null && endDate != null && endDate.isBefore(startDate) -> PlanProblem.DATES
        else -> null
    }

    fun json(id: String): JsonObject = buildJsonObject {
        put("id", id)
        put("agricultural_year", agriculturalYear)
        put("season_type", seasonType)
        put("name", name.trim())
        put("start_date", startDate?.let { JsonPrimitive(it.toString()) } ?: JsonNull)
        put("end_date", endDate?.let { JsonPrimitive(it.toString()) } ?: JsonNull)
    }

    companion object {
        val SEASON_TYPES = listOf("rabi", "kharif", "zaid", "other")
        private val YEAR = Regex("""^(\d{4})-(\d{2})$""")

        /** `YYYY-YY` where YY is the next year, e.g. 2026-27. */
        fun validYear(s: String): Boolean {
            val m = YEAR.matchEntire(s) ?: return false
            return m.groupValues[2].toInt() == (m.groupValues[1].toInt() + 1) % 100
        }

        /** The agricultural year a date falls in, assuming it starts in April (a default only). */
        fun yearOf(date: LocalDate): String {
            val start = if (date.monthValue >= 4) date.year else date.year - 1
            return "%d-%02d".format(start, (start + 1) % 100)
        }
    }
}

enum class PlanProblem { YEAR, SEASON, NAME, DATES }

object Statuses {
    val ALL = listOf("planned", "land_preparation", "sown", "growing", "harvesting", "harvested", "fallow")
    val PURPOSES = listOf("cash_crop", "animal_fodder", "household_vegetables", "other")
}

/** Times entered by the farmer (design D7). */
object FarmTime {
    const val DEFAULT_ZONE = "Asia/Kolkata"

    /** A date and time picked in the farm's time zone, as the UTC instant sent to the server. */
    fun toInstant(local: LocalDateTime, zone: String): Instant = local.atZone(ZoneId.of(zone)).toInstant()

    fun iso(i: Instant): String = DateTimeFormatter.ISO_INSTANT.format(i.truncatedTo(ChronoUnit.MILLIS))

    /** The app allows no future happened_at (spec); a minute's slack for the picker. */
    fun isFuture(happenedAt: Instant, now: Instant): Boolean = happenedAt.isAfter(now.plusSeconds(60))
}

/**
 * Every planning edit the farmer makes goes through here: the phone makes the IDs, the
 * request is fixed, and it is queued before anything is sent (spec phone-planning).
 */
class Planner(
    private val db: FarmTwinDatabase,
    private val clock: Clock,
    private val newId: () -> String = { UUID.randomUUID().toString() },
    private val requestSync: () -> Unit = {},
) {
    private val outbox = db.outboxDao()

    private suspend fun queue(
        kind: String,
        method: String,
        path: String,
        body: JsonElement?,
        opId: String? = null,
        needs: List<String?> = emptyList(),
        creates: String? = null,
        target: String? = null,
    ): Long {
        val seq = outbox.insert(
            OutboxEntity(
                kind = kind,
                opId = opId,
                method = method,
                path = path,
                bodyJson = body?.toString(),
                needs = needs.filterNotNull().distinct().joinToString(","),
                creates = creates,
                target = target,
                createdAtMs = clock.nowMs(),
            ),
        )
        requestSync()
        return seq
    }

    suspend fun setFarm(name: String, timezone: String?) = queue(
        OutboxEntity.KIND_FARM, "PUT", "/api/farm",
        buildJsonObject {
            put("name", name.trim())
            if (timezone != null) put("timezone", timezone)
        },
        target = "farm",
    )

    /** Use a finished walk as the farm boundary; returns the new boundary's ID. */
    suspend fun setFarmBoundary(walkId: String): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_FARM_BOUNDARY, "POST", "/api/farm/boundaries",
            buildJsonObject { put("id", id); put("walk_id", walkId) },
            opId = id, needs = listOf(walkId) + pendingFarm(), creates = id, target = "farm",
        )
        db.walkDao().setUsedFor(walkId, "farm boundary")
        return id
    }

    /** A queued farm edit not yet done: a boundary must wait for it (no_farm otherwise). */
    private suspend fun pendingFarm(): List<String> =
        outbox.open().filter { it.kind == OutboxEntity.KIND_FARM }.map { "seq:${it.seq}" }

    suspend fun createPlan(fields: PlanFields): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_PLAN_CREATE, "POST", "/api/plans", fields.json(id),
            opId = id, needs = pendingBoundary(), creates = id, target = id,
        )
        return id
    }

    /** A copy of [sourceId]; its sections get IDs the phone can work out ([Uuid5.copiedSection]). */
    suspend fun copyPlan(sourceId: String, fields: PlanFields): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_PLAN_COPY, "POST", "/api/plans/$sourceId/copy", fields.json(id),
            opId = id, needs = listOf(sourceId), creates = id, target = id,
        )
        return id
    }

    /** A plan needs the farm boundary: wait for one still queued. */
    private suspend fun pendingBoundary(): List<String> =
        outbox.open().filter { it.kind == OutboxEntity.KIND_FARM_BOUNDARY }.mapNotNull { it.creates }

    suspend fun editPlan(planId: String, changes: JsonObject) = queue(
        OutboxEntity.KIND_PLAN_EDIT, "PATCH", "/api/plans/$planId", changes,
        needs = listOf(planId), target = planId,
    )

    suspend fun addSection(planId: String, name: String?, crop: String, purpose: String, walkId: String): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_SECTION_ADD, "POST", "/api/plans/$planId/sections",
            buildJsonObject {
                put("id", id)
                put("name", name?.trim()?.ifEmpty { null }?.let(::JsonPrimitive) ?: JsonNull)
                put("crop", crop.trim())
                put("purpose", purpose)
                put("walk_id", walkId)
            },
            opId = id, needs = listOf(planId, walkId), creates = id, target = planId,
        )
        db.walkDao().setUsedFor(walkId, "section")
        return id
    }

    /** Section edits also need their plan: a copied section exists once its plan's copy is done. */
    suspend fun editSection(planId: String, sectionId: String, changes: JsonObject) = queue(
        OutboxEntity.KIND_SECTION_EDIT, "PATCH", "/api/sections/$sectionId", changes,
        needs = listOf(planId, sectionId), target = sectionId,
    )

    suspend fun rewalkSection(planId: String, sectionId: String, walkId: String): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_SECTION_BOUNDARY, "PUT", "/api/sections/$sectionId/boundary",
            buildJsonObject { put("id", id); put("walk_id", walkId) },
            opId = id, needs = listOf(planId, sectionId, walkId), creates = id, target = sectionId,
        )
        db.walkDao().setUsedFor(walkId, "section re-walk")
        return id
    }

    suspend fun removeSection(planId: String, sectionId: String) = queue(
        OutboxEntity.KIND_SECTION_REMOVE, "POST", "/api/sections/$sectionId/remove", JsonObject(emptyMap()),
        needs = listOf(planId, sectionId), target = sectionId,
    )

    /** A status event; [happenedAt] is already in UTC (see [FarmTime]). */
    suspend fun recordEvent(planId: String, sectionId: String, status: String, happenedAt: Instant, note: String?): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_EVENT, "POST", "/api/sections/$sectionId/events",
            buildJsonObject {
                put("id", id)
                put("status", status)
                put("happened_at", FarmTime.iso(happenedAt))
                put("entered_at", FarmTime.iso(Instant.ofEpochMilli(clock.nowMs())))
                put("note", note?.trim()?.ifEmpty { null }?.let(::JsonPrimitive) ?: JsonNull)
            },
            opId = id, needs = listOf(planId, sectionId), creates = id, target = sectionId,
        )
        return id
    }

    suspend fun retractEvent(planId: String, sectionId: String, eventId: String, note: String? = null): String {
        val id = newId()
        queue(
            OutboxEntity.KIND_EVENT, "POST", "/api/sections/$sectionId/events",
            buildJsonObject {
                put("id", id)
                put("retracts", eventId)
                put("entered_at", FarmTime.iso(Instant.ofEpochMilli(clock.nowMs())))
                put("note", note?.trim()?.ifEmpty { null }?.let(::JsonPrimitive) ?: JsonNull)
            },
            opId = id, needs = listOf(planId, sectionId, eventId), creates = id, target = sectionId,
        )
        return id
    }

    /**
     * Discard an edit that is not done, and every edit that depends on it, directly or
     * through another (spec: discarding a refused edit also discards its held edits).
     * Returns what would be discarded when [confirm] is false.
     */
    suspend fun discard(seq: Long, confirm: Boolean = true): List<OutboxEntity> {
        val open = outbox.open()
        val first = open.firstOrNull { it.seq == seq } ?: return emptyList()
        val chain = mutableListOf(first)
        val made = mutableSetOf<String>().apply { first.creates?.let(::add); add("seq:${first.seq}") }
        for (row in open) {
            if (row.seq <= seq || row in chain) continue
            if (row.needIds().any { it in made }) {
                chain += row
                row.creates?.let(made::add)
                made += "seq:${row.seq}"
            }
        }
        if (confirm) outbox.discard(chain.map { it.seq })
        return chain
    }
}
