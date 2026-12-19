package farm.farmtwin.app.data

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.sync.CacheKeys
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime

/** Task 3.3 (spec phone-planning: last server data viewable offline, design D4). */
@RunWith(RobolectricTestRunner::class)
class PlanningViewTest {
    private val env = TestEnv()
    private val planner = Planner(env.db, env.clock)

    @After
    fun tearDown() = env.close()

    private val planId = "11111111-1111-4111-8111-111111111111"
    private val sectionId = "22222222-2222-4222-8222-222222222222"
    private val planJson = """{"id":"$planId","farm_id":"f","farm_boundary_id":"b","farm_boundary_version":1,
        "agricultural_year":"2026-27","season_type":"rabi","name":"Rabi 2026","start_date":"2026-11-01",
        "end_date":null,"archived":false,"created_at":"2026-10-01T00:00:00Z","source_plan_id":null,
        "farm_area":{"m2":40468.6,"acres":10.0},
        "sections":[{"id":"$sectionId","plan_id":"$planId","name":"North","crop":"wheat","purpose":"cash_crop",
          "removed_at":null,"created_at":"2026-10-02T00:00:00Z",
          "boundary":{"id":"x","walk_id":"w","polygon":{"type":"Polygon","coordinates":[[[76.7,30.7],[76.8,30.7],[76.8,30.8],[76.7,30.7]]]}},
          "area":{"m2":4046.86,"acres":1.0},"share_of_farm_pct":10.0,
          "current_status":{"status":"planned","happened_at":"2026-10-02T00:00:00Z","event_id":"e"}}]}"""

    @Test
    fun cachedPlanShowsItsTimePlusWaitingEdits() = runBlocking<Unit> {
        val eight = 1_796_000_000_000L
        val cache = CacheEntity(CacheKeys.plan(planId), planJson, eight)
        env.db.cacheDao().put(cache)
        // made offline after the cache was read
        env.clock.now = eight + 6 * 3_600_000
        planner.recordEvent(planId, sectionId, "sown", Instant.parse("2026-11-03T03:30:00Z"), null)
        planner.editPlan(planId, kotlinx.serialization.json.buildJsonObject { put("name", kotlinx.serialization.json.JsonPrimitive("Rabi 26-27")) })

        val v = PlanningView.plan(planId, env.db.cacheDao().get(CacheKeys.plan(planId)), null, env.db.outboxDao().open(), emptyMap())!!
        assertEquals(eight, v.asOfMs) // "as of 08:00"
        assertEquals("Rabi 26-27", v.name)
        assertEquals(1, v.pending.size)
        val s = v.sections.single()
        assertEquals("sown", s.status) // the queued event, marked waiting
        assertEquals(OutboxEntity.STATE_WAITING, s.pending.single().state)
        assertEquals(10.0, s.sharePct!!, 0.0) // shares stay the server's
        assertEquals(1.0, s.area.getValue("acres"), 0.0)
    }

    @Test
    fun planMadeOfflineIsListedWithItsSections() = runBlocking<Unit> {
        val walk = WalkEntity(id = "33333333-3333-4333-8333-333333333333", startedAtMs = 0, state = WalkEntity.STATE_FINISHED,
            resultJson = """{"polygon":{"type":"Polygon","coordinates":[[[76.7,30.7],[76.8,30.7],[76.8,30.8],[76.7,30.7]]]},
                "area":{"m2":1.0},"points":{"total":1,"clean":1,"flagged":0}}""")
        env.db.walkDao().insert(walk)
        val id = planner.createPlan(PlanFields("2027-28", "kharif", "Kharif 2027", LocalDate.of(2027, 6, 1), null))
        val sid = planner.addSection(id, "East", "paddy", "cash_crop", walk.id)
        val rows = env.db.outboxDao().open()
        val list = PlanningView.plans(null, rows)
        assertEquals("Kharif 2027", list.single().name)
        assertEquals(OutboxEntity.STATE_WAITING, list.single().pending.single().state)
        val p = PlanningView.plan(id, null, null, rows, mapOf(walk.id to walk))!!
        val s = p.sections.single()
        assertEquals(sid, s.id)
        assertEquals(4, s.ring.size) // drawn from the walk's own result
        assertTrue(s.area.isEmpty()) // no area until the server has the section
        assertNull(p.asOfMs)
    }

    @Test
    fun doneEditStaysShownUntilTheCacheIsReadAgain() {
        val row = OutboxEntity(seq = 1, kind = OutboxEntity.KIND_EVENT, opId = "e", method = "POST", path = "/p",
            bodyJson = "{}", createdAtMs = 0, state = OutboxEntity.STATE_DONE, doneAtMs = 100)
        assertEquals(1, PlanningView.unreflected(listOf(row), 50).size)
        assertEquals(0, PlanningView.unreflected(listOf(row), 150).size)
    }

    @Test
    fun queuedRetractMarksTheEventRetracted() = runBlocking<Unit> {
        val history = """{"events":[{"id":"e1","section_id":"$sectionId","kind":"status","status":"harvested",
            "retracts":null,"happened_at":"2026-11-05T00:00:00Z","entered_at":"2026-11-05T00:00:00Z",
            "received_at":"2026-11-05T00:00:01Z","note":null,"retracted":false,"retracted_by":null}]}"""
        env.db.cacheDao().put(CacheEntity(CacheKeys.events(sectionId), history, 0))
        env.clock.now = Instant.parse("2026-11-06T00:00:00Z").toEpochMilli()
        planner.retractEvent(planId, sectionId, "e1")
        val ev = PlanningView.events(sectionId, env.db.cacheDao().get(CacheKeys.events(sectionId)), env.db.outboxDao().open())
        assertEquals(2, ev.size)
        assertTrue(ev.first { it.id == "e1" }.retracted)
        assertEquals("retract", ev.last().kind)
    }

    @Test
    fun backdatedSowingInKolkataIsSentInUtc() {
        // spec: on 10 Nov, "sown" at 3 Nov 09:00 local time
        val i = FarmTime.toInstant(LocalDateTime.of(2026, 11, 3, 9, 0), "Asia/Kolkata")
        assertEquals("2026-11-03T03:30:00Z", FarmTime.iso(i))
        val now = Instant.parse("2026-11-10T06:00:00Z")
        assertTrue(!FarmTime.isFuture(i, now))
        assertTrue(FarmTime.isFuture(now.plusSeconds(3600), now))
    }

    @Test
    fun planDatesAndYears() {
        assertTrue(PlanFields.validYear("2026-27"))
        assertTrue(PlanFields.validYear("2099-00"))
        assertTrue(!PlanFields.validYear("2026-28"))
        assertTrue(!PlanFields.validYear("26-27"))
        assertEquals("2026-27", PlanFields.yearOf(LocalDate.of(2026, 11, 1)))
        assertEquals("2025-26", PlanFields.yearOf(LocalDate.of(2026, 2, 1)))
        val f = PlanFields("2026-27", "rabi", "R", LocalDate.of(2026, 11, 1), LocalDate.of(2026, 10, 1))
        assertEquals(PlanProblem.DATES, f.problem())
        assertEquals("2026-11-01", f.copy(endDate = null).json("x")["start_date"].toString().trim('"'))
    }

    @Test
    fun noAdminTokenHidesPlanningButWalksStillWork() = runBlocking<Unit> {
        env.settings.setDeviceTokenStatus(TokenStatus.OK)
        assertTrue(!PlanningAccess.visible(env.settings.current()))
        // a walk finished while no admin token was saved waits, unused
        env.db.walkDao().insert(WalkEntity(id = "w1", startedAtMs = 0, state = WalkEntity.STATE_FINISHED, resultJson = "{}"))
        // the farmer adds an admin token the server accepts
        env.settings.setAdminTokenStatus(TokenStatus.OK)
        assertTrue(PlanningAccess.visible(env.settings.current()))
        val usable = PlanningAccess.usableWalks(env.db.walkDao().allNow())
        assertEquals(listOf("w1"), usable.map { it.id })
        planner.setFarmBoundary("w1")
        // the same walk can still be picked, e.g. as a section covering the whole farm
        env.db.walkDao().insert(WalkEntity(id = "w2", startedAtMs = 1, state = WalkEntity.STATE_FINISHED, resultJson = "{}"))
        assertEquals(listOf("w2", "w1"), PlanningAccess.usableWalks(env.db.walkDao().allNow()).map { it.id })
        env.db.walkDao().setUsedFor("w1", "section")
        env.db.walkDao().setUsedFor("w1", "section")
        assertEquals("farm boundary, section", env.db.walkDao().get("w1")!!.usedFor)
    }
}
