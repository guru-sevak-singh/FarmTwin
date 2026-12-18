package farm.farmtwin.app.data

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey

/**
 * One recorded GPS fix (design D4). The raw columns are written once, at insert, and never
 * changed: [PointDao] has no statement that updates them. Only the sync columns change.
 */
@Entity(
    tableName = "point",
    indices = [Index(value = ["state", "recorded_at_ms"]), Index(value = ["walk_id"])],
)
data class PointEntity(
    // --- raw columns ---
    @PrimaryKey val id: String,
    @ColumnInfo(name = "recorded_at_ms") val recordedAtMs: Long,
    val lat: Double,
    val lon: Double,
    @ColumnInfo(name = "altitude_m") val altitudeM: Double? = null,
    @ColumnInfo(name = "accuracy_m") val accuracyM: Double? = null,
    @ColumnInfo(name = "vertical_accuracy_m") val verticalAccuracyM: Double? = null,
    @ColumnInfo(name = "speed_mps") val speedMps: Double? = null,
    @ColumnInfo(name = "bearing_deg") val bearingDeg: Double? = null,
    @ColumnInfo(name = "battery_pct") val batteryPct: Int? = null,
    val provider: String = PROVIDER_GPS,
    // always null in this change; boundary walks come in android-walks-planning
    @ColumnInfo(name = "walk_id") val walkId: String? = null,
    // kept on the phone only, to diagnose time problems; never sent
    @ColumnInfo(name = "elapsed_realtime_ns") val elapsedRealtimeNs: Long = 0,
    // --- sync columns ---
    val state: String = STATE_UNSENT,
    val reason: String? = null,
    @ColumnInfo(name = "synced_at_ms") val syncedAtMs: Long? = null,
) {
    companion object {
        const val PROVIDER_GPS = "gps"
        const val STATE_UNSENT = "UNSENT"
        const val STATE_SYNCED = "SYNCED"
        const val STATE_REJECTED = "REJECTED"
        const val STATE_CONFLICT = "CONFLICT"
    }
}
