package farm.farmtwin.app.data

import android.location.Location
import java.util.UUID

/** The parts of a satellite fix that become a point. Built from a [Location] by [fromLocation]. */
data class Fix(
    val timeMs: Long,
    val lat: Double,
    val lon: Double,
    val altitudeM: Double? = null,
    val accuracyM: Float? = null,
    val verticalAccuracyM: Float? = null,
    val speedMps: Float? = null,
    val bearingDeg: Float? = null,
    val elapsedRealtimeNs: Long = 0,
) {
    companion object {
        /** Optional values exist only when the fix reports them (spec phone-gps-recording). */
        fun fromLocation(l: Location): Fix = Fix(
            timeMs = l.time, // satellite time, UTC (design D2), never the phone's clock
            lat = l.latitude,
            lon = l.longitude,
            altitudeM = if (l.hasAltitude()) l.altitude else null,
            accuracyM = if (l.hasAccuracy()) l.accuracy else null,
            verticalAccuracyM = if (l.hasVerticalAccuracy()) l.verticalAccuracyMeters else null,
            speedMps = if (l.hasSpeed()) l.speed else null,
            bearingDeg = if (l.hasBearing()) l.bearing else null,
            elapsedRealtimeNs = l.elapsedRealtimeNanos,
        )
    }
}

object PointMapper {
    fun toPoint(
        fix: Fix,
        batteryPct: Int?,
        walkId: String? = null,
        id: String = UUID.randomUUID().toString(),
    ): PointEntity =
        PointEntity(
            id = id,
            recordedAtMs = fix.timeMs,
            lat = fix.lat,
            lon = fix.lon,
            altitudeM = fix.altitudeM?.takeIf { it.isFinite() },
            accuracyM = fix.accuracyM?.let(::exactDecimal),
            verticalAccuracyM = fix.verticalAccuracyM?.let(::exactDecimal),
            speedMps = fix.speedMps?.let(::exactDecimal),
            bearingDeg = fix.bearingDeg?.let(::exactDecimal)?.let(::normaliseBearing),
            batteryPct = batteryPct?.takeIf { it in 0..100 },
            provider = PointEntity.PROVIDER_GPS,
            walkId = walkId,
            elapsedRealtimeNs = fix.elapsedRealtimeNs,
        )

    /**
     * A float as the decimal the receiver reported (3.9f becomes 3.9, not 3.9000000953674316).
     * Non-finite values are left out.
     */
    fun exactDecimal(f: Float): Double? = if (f.isFinite()) f.toString().toDouble() else null

    /** Into the server's range [0, 360): 360.0 becomes 0.0, -90.0 becomes 270.0. */
    fun normaliseBearing(deg: Double): Double {
        val r = deg % 360.0
        val n = if (r < 0) r + 360.0 else r
        return if (n >= 360.0) 0.0 else n + 0.0 // + 0.0 turns -0.0 into 0.0
    }
}
