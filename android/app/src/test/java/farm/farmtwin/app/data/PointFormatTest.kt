package farm.farmtwin.app.data

import android.location.Location
import android.location.LocationManager
import org.robolectric.RobolectricTestRunner
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Instant

/** Spec phone-gps-recording: point fields, time and the deterministic upload format. */
@RunWith(RobolectricTestRunner::class)
class PointFormatTest {
    private val t = Instant.parse("2026-12-01T10:00:00.250Z").toEpochMilli()

    @Test
    fun timestampHasMillisecondsAndZ() {
        assertEquals("2026-12-01T10:00:00.250Z", PointJson.formatRecordedAt(t))
        assertEquals("2026-12-01T10:00:00.000Z", PointJson.formatRecordedAt(t - 250)) // .000 kept
    }

    @Test
    fun recordedAtIsTheFixTimeNotThePhoneClock() {
        val p = PointMapper.toPoint(Fix(timeMs = t, lat = 1.0, lon = 2.0), batteryPct = 50)
        assertEquals(t, p.recordedAtMs)
        assertTrue(PointJson.point(p).contains("\"recorded_at\":\"2026-12-01T10:00:00.250Z\""))
    }

    @Test
    fun bearing360BecomesZero() {
        val p = PointMapper.toPoint(Fix(timeMs = t, lat = 1.0, lon = 2.0, bearingDeg = 360f), null)
        assertEquals(0.0, p.bearingDeg!!, 0.0)
        assertEquals(270.0, PointMapper.normaliseBearing(-90.0), 0.0)
        assertEquals(359.5, PointMapper.normaliseBearing(359.5), 0.0)
        assertEquals("0.0", PointMapper.normaliseBearing(-0.0).toString())
    }

    @Test
    fun missingBearingIsLeftOutNotZero() {
        val p = PointMapper.toPoint(Fix(timeMs = t, lat = 1.0, lon = 2.0), batteryPct = null)
        assertNull(p.bearingDeg)
        val json = PointJson.point(p)
        for (absent in listOf("bearing_deg", "altitude_m", "accuracy_m", "vertical_accuracy_m", "speed_mps", "battery_pct", "walk_id")) {
            assertFalse("$absent must be left out", json.contains(absent))
        }
    }

    @Test
    fun locationWithoutBearingOrSpeedHasNoneOfThem() {
        val l = Location(LocationManager.GPS_PROVIDER).apply {
            time = t
            latitude = 30.123456789012
            longitude = 76.987654321098
            accuracy = 35f // low accuracy is still kept (judging quality is the server's job)
        }
        val fix = Fix.fromLocation(l)
        assertNull(fix.bearingDeg)
        assertNull(fix.speedMps)
        assertNull(fix.altitudeM)
        val p = PointMapper.toPoint(fix, 77)
        assertEquals(35.0, p.accuracyM!!, 0.0)
        assertEquals(30.123456789012, p.lat, 0.0) // full double precision
        assertEquals("gps", p.provider)
    }

    @Test
    fun floatsKeepTheReportedDecimal() {
        val p = PointMapper.toPoint(Fix(timeMs = t, lat = 1.0, lon = 2.0, accuracyM = 3.9f, speedMps = 0.1f), 50)
        assertEquals("3.9", p.accuracyM.toString())
        assertEquals("0.1", p.speedMps.toString())
    }

    @Test
    fun batteryOutsideRangeIsLeftOut() {
        assertNull(PointMapper.toPoint(Fix(timeMs = t, lat = 1.0, lon = 2.0), Int.MIN_VALUE).batteryPct)
        assertEquals(100, PointMapper.toPoint(Fix(timeMs = t, lat = 1.0, lon = 2.0), 100).batteryPct)
    }

    @Test
    fun serialisationIsDeterministicWithFixedFieldOrder() {
        val p = PointEntity(
            id = "4b2a8d0e-1f6c-4a8b-9d3e-2c1b0a9f8e7d",
            recordedAtMs = t,
            lat = 30.7046123456789,
            lon = 76.7179498765432,
            altitudeM = 312.5,
            accuracyM = 3.9,
            verticalAccuracyM = 6.0,
            speedMps = 2.5,
            bearingDeg = 180.25,
            batteryPct = 64,
            elapsedRealtimeNs = 123, // never sent
            state = PointEntity.STATE_SYNCED, // never sent
        )
        val expected = """{"id":"4b2a8d0e-1f6c-4a8b-9d3e-2c1b0a9f8e7d","recorded_at":"2026-12-01T10:00:00.250Z",""" +
            """"lat":30.7046123456789,"lon":76.7179498765432,"altitude_m":312.5,"accuracy_m":3.9,""" +
            """"vertical_accuracy_m":6.0,"speed_mps":2.5,"bearing_deg":180.25,"battery_pct":64,"provider":"gps"}"""
        assertEquals(expected, PointJson.point(p))
        assertEquals(PointJson.point(p), PointJson.point(p.copy()))
        // and it parses back to the same numbers
        val obj = Json.parseToJsonElement(PointJson.batch(listOf(p))).jsonObject
        val first = (obj["points"] as kotlinx.serialization.json.JsonArray)[0].jsonObject
        assertEquals(30.7046123456789, first["lat"]!!.jsonPrimitive.content.toDouble(), 0.0)
    }

    @Test
    fun tinyAndHugeNumbersAreValidJson() {
        val p = PointEntity(id = "a", recordedAtMs = t, lat = 1.0E-7, lon = -0.00001, altitudeM = 1.0E7)
        Json.parseToJsonElement(PointJson.point(p)) // throws if not valid JSON
    }
}
