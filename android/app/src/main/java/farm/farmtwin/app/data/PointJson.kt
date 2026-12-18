package farm.farmtwin.app.data

import kotlinx.serialization.json.JsonPrimitive
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/**
 * Deterministic upload JSON (design D4): fixed field order, Kotlin's shortest round-trip
 * Double text, absent fields left out. The same point always gives the same bytes, so a
 * resend is byte-identical and the server reports it as a duplicate.
 */
object PointJson {
    // ISO_INSTANT is not used: it drops ".000" when the milliseconds are zero.
    private val RECORDED_AT: DateTimeFormatter =
        DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(ZoneOffset.UTC)

    fun formatRecordedAt(epochMs: Long): String = RECORDED_AT.format(Instant.ofEpochMilli(epochMs))

    fun point(p: PointEntity): String = buildString {
        append('{')
        field("id", JsonPrimitive(p.id).toString(), first = true)
        field("recorded_at", JsonPrimitive(formatRecordedAt(p.recordedAtMs)).toString())
        field("lat", p.lat.toString())
        field("lon", p.lon.toString())
        p.altitudeM?.let { field("altitude_m", it.toString()) }
        p.accuracyM?.let { field("accuracy_m", it.toString()) }
        p.verticalAccuracyM?.let { field("vertical_accuracy_m", it.toString()) }
        p.speedMps?.let { field("speed_mps", it.toString()) }
        p.bearingDeg?.let { field("bearing_deg", it.toString()) }
        p.batteryPct?.let { field("battery_pct", it.toString()) }
        field("provider", JsonPrimitive(p.provider).toString())
        p.walkId?.let { field("walk_id", JsonPrimitive(it).toString()) }
        append('}')
    }

    fun batch(points: List<PointEntity>): String =
        points.joinToString(separator = ",", prefix = "{\"points\":[", postfix = "]}") { point(it) }

    private fun StringBuilder.field(name: String, json: String, first: Boolean = false) {
        if (!first) append(',')
        append('"').append(name).append("\":").append(json)
    }
}
