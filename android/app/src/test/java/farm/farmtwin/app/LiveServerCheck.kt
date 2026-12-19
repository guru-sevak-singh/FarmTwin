package farm.farmtwin.app

import farm.farmtwin.app.data.OutboxEntity
import farm.farmtwin.app.data.PlanFields
import farm.farmtwin.app.data.Planner
import farm.farmtwin.app.data.PlanningView
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.data.WalkResult
import farm.farmtwin.app.sync.CacheKeys
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.time.Instant
import java.time.LocalDate
import java.util.UUID
import kotlin.math.cos

/**
 * Task 5.1, the server side: the app's own sync code against a real FarmTwin backend. Skipped
 * unless FARMTWIN_LIVE_URL, FARMTWIN_LIVE_DEVICE_TOKEN and FARMTWIN_LIVE_ADMIN_TOKEN are set;
 * point it only at a server whose database is NOT production (it creates walks, a farm
 * boundary, a plan, a section and a status event).
 */
@RunWith(RobolectricTestRunner::class)
class LiveServerCheck {
    private val url = System.getenv("FARMTWIN_LIVE_URL")
    private val env by lazy { TestEnv(baseUrl = url) }

    @After
    fun tearDown() {
        if (url != null) env.close()
    }

    /** A walk around a square of [sideM] metres, at 2 m/s with a point a second, accuracy 4 m. */
    private fun square(walkId: String, lat0: Double, lon0: Double, sideM: Double, startMs: Long): List<PointEntity> {
        val dLat = sideM / 111_320.0
        val dLon = sideM / (111_320.0 * cos(Math.toRadians(lat0)))
        val corners = listOf(lat0 to lon0, lat0 to lon0 + dLon, lat0 + dLat to lon0 + dLon, lat0 + dLat to lon0)
        val perSide = (sideM / 2.0).toInt()
        val out = mutableListOf<PointEntity>()
        for (s in 0 until 4) {
            val (aLat, aLon) = corners[s]
            val (bLat, bLon) = corners[(s + 1) % 4]
            for (k in 0 until perSide) {
                val f = k.toDouble() / perSide
                out += PointEntity(
                    id = UUID.randomUUID().toString(),
                    recordedAtMs = startMs + out.size * 1000L,
                    lat = aLat + (bLat - aLat) * f,
                    lon = aLon + (bLon - aLon) * f,
                    accuracyM = 4.0,
                    walkId = walkId,
                )
            }
        }
        return out
    }

    private suspend fun walk(points: List<PointEntity>, id: String) {
        env.db.walkDao().insert(WalkEntity(id = id, startedAtMs = points.first().recordedAtMs, state = WalkEntity.STATE_ACTIVE))
        withContext(Dispatchers.IO) { env.dao.insertAll(points) }
        env.db.walkDao().markWaiting(id, points.last().recordedAtMs, points.size)
    }

    private suspend fun syncUntilQuiet() {
        repeat(20) {
            env.engine.runOnce(force = true)
            val busy = env.dao.unsentCountNow() > 0 || env.db.walkDao().waiting().isNotEmpty() ||
                env.db.outboxDao().waitingCount() > 0
            if (!busy) return
        }
    }

    @Test
    fun walksFarmPlanSectionAndEventReachTheServer() = runBlocking<Unit> {
        assumeTrue("set FARMTWIN_LIVE_URL to run", url != null)
        env.clock.now = System.currentTimeMillis()
        env.tokens.save(TokenKind.DEVICE, System.getenv("FARMTWIN_LIVE_DEVICE_TOKEN"))
        env.tokens.save(TokenKind.ADMIN, System.getenv("FARMTWIN_LIVE_ADMIN_TOKEN"))
        env.settings.setDeviceTokenStatus(TokenStatus.OK)
        env.settings.setAdminTokenStatus(TokenStatus.OK)

        // days in the past, so these points can't interleave with the phone's real ones
        val start = env.clock.now - 5L * 24 * 3600 * 1000
        val farmWalk = UUID.randomUUID().toString()
        val sectionWalk = UUID.randomUUID().toString()
        walk(square(farmWalk, 26.80, 75.80, 200.0, start), farmWalk)
        walk(square(sectionWalk, 26.8003, 75.8003, 80.0, start + 3_600_000), sectionWalk)
        syncUntilQuiet()

        val farmResult = WalkResult.parse(env.db.walkDao().get(farmWalk)!!.resultJson)!!
        println("farm walk: ${farmResult.areas["m2"]} m2 (expected about 40,000), clean ${farmResult.clean} of ${farmResult.total}")
        assertEquals(40_000.0, farmResult.areas.getValue("m2"), 400.0)
        assertEquals(WalkEntity.STATE_FINISHED, env.db.walkDao().get(sectionWalk)!!.state)

        val planner = Planner(env.db, env.clock)
        planner.setFarm("FarmTwin test farm", "Asia/Kolkata")
        planner.setFarmBoundary(farmWalk)
        val plan = planner.createPlan(
            PlanFields("2026-27", "rabi", "Live check ${Instant.ofEpochMilli(env.clock.now)}", LocalDate.of(2026, 11, 1), LocalDate.of(2027, 4, 15)),
        )
        val section = planner.addSection(plan, "Live check section", "wheat", "cash_crop", sectionWalk)
        planner.recordEvent(plan, section, "sown", Instant.ofEpochMilli(env.clock.now - 3_600_000), "live check")
        syncUntilQuiet()

        val rows = env.db.outboxDao().open()
        rows.forEach { println("not done: ${it.kind} ${it.state} ${it.lastErrorJson}") }
        assertTrue(rows.isEmpty())

        env.cacheStep.refreshAll()
        env.cacheStep.refresh(CacheKeys.plan(plan))
        val view = PlanningView.plan(plan, env.db.cacheDao().get(CacheKeys.plan(plan)), null, emptyList(), emptyMap())!!
        val s = view.sections.single()
        println("section: ${s.area["m2"]} m2, ${s.sharePct} % of the farm, status ${s.status}")
        assertEquals("sown", s.status)
        assertEquals(6_400.0, s.area.getValue("m2"), 100.0)
        assertEquals(16.0, s.sharePct!!, 0.5)
        assertEquals(OutboxEntity.STATE_DONE, env.db.outboxDao().creating(section).single().state)
    }
}
