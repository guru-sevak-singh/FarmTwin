package farm.farmtwin.app.sync

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.data.OutboxEntity
import farm.farmtwin.app.data.PlanFields
import farm.farmtwin.app.data.Planner
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.Uuid5
import farm.farmtwin.app.data.WalkEntity
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.time.Instant
import java.time.LocalDate
import java.util.UUID

/** Tasks 3.1 and 3.2 (spec phone-planning, design D3): queue order, dependencies, outcomes. */
@RunWith(RobolectricTestRunner::class)
class PlanningQueueTest {
    private val env = TestEnv()
    private var n = 0
    private val planner = Planner(env.db, env.clock, newId = { "00000000-0000-4000-8000-%012d".format(++n) })

    /** "METHOD path" of every planning request, in order (GETs of the cache left out). */
    private val sent = mutableListOf<String>()
    private val bodies = mutableListOf<String>()
    private val auth = mutableListOf<String?>()
    private var answer: (RecordedRequest) -> MockResponse = { ok() }

    private fun ok(code: Int = 201) = MockResponse().setResponseCode(code).setBody("{}")

    init {
        env.server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.method == "GET") return MockResponse().setResponseCode(200).setBody("""{"plans":[]}""")
                sent += "${request.method} ${request.path}"
                bodies += request.body.readUtf8()
                auth += request.getHeader("Authorization")
                return answer(request)
            }
        }
        runBlocking {
            env.tokens.save(TokenKind.ADMIN, "fta_admin")
            env.settings.setAdminTokenStatus(TokenStatus.OK)
            env.tokens.save(TokenKind.DEVICE, "ftd_device")
            env.settings.setDeviceTokenStatus(TokenStatus.OK)
        }
    }

    @After
    fun tearDown() = env.close()

    private val fields = PlanFields("2026-27", "rabi", "Rabi 2026", LocalDate.of(2026, 11, 1), LocalDate.of(2027, 4, 15))

    private suspend fun walk(state: String): String {
        val id = UUID.randomUUID().toString()
        env.db.walkDao().insert(WalkEntity(id = id, startedAtMs = 0, state = state))
        return id
    }

    private suspend fun noDeviceToken() {
        env.tokens.clear(TokenKind.DEVICE)
        env.settings.setDeviceTokenStatus(TokenStatus.NONE)
    }

    private suspend fun row(seq: Long) = env.db.outboxDao().get(seq)!!
    private suspend fun stateOf(seq: Long) = row(seq).state

    private suspend fun seqOf(creates: String) = env.db.outboxDao().creating(creates).single().seq

    @Test
    fun planSectionAndEventMadeOfflineGoInOrder() = runBlocking<Unit> {
        val w = walk(WalkEntity.STATE_FINISHED)
        val plan = planner.createPlan(fields)
        val section = planner.addSection(plan, "North", "wheat", "cash_crop", w)
        planner.recordEvent(plan, section, "sown", Instant.parse("2026-11-03T03:30:00Z"), null)
        env.engine.runOnce()
        assertEquals(
            listOf("POST /api/plans", "POST /api/plans/$plan/sections", "POST /api/sections/$section/events"),
            sent,
        )
        assertTrue(auth.all { it == "Bearer fta_admin" })
        assertEquals(0, env.db.outboxDao().waitingCount())
        val plan0 = Json.parseToJsonElement(bodies[0]).jsonObject
        assertEquals("2026-11-01", plan0["start_date"]!!.jsonPrimitive.content)
        assertEquals(plan, plan0["id"]!!.jsonPrimitive.content)
    }

    @Test
    fun sectionWaitsForItsWalk() = runBlocking<Unit> {
        noDeviceToken() // so the test walk stays WAITING
        val plan = planner.createPlan(fields)
        val w = walk(WalkEntity.STATE_WAITING)
        val section = planner.addSection(plan, null, "wheat", "cash_crop", w)
        env.engine.runOnce()
        assertEquals(listOf("POST /api/plans"), sent)
        assertEquals(OutboxEntity.STATE_WAITING, stateOf(seqOf(section)))

        env.db.walkDao().settle(w, WalkEntity.STATE_FINISHED, "{}", null)
        env.engine.runOnce(force = true)
        assertEquals("POST /api/plans/$plan/sections", sent.last())
        assertEquals(OutboxEntity.STATE_DONE, stateOf(seqOf(section)))
    }

    @Test
    fun eventForARefusedSectionIsHeldButOthersGo() = runBlocking<Unit> {
        val w1 = walk(WalkEntity.STATE_FINISHED)
        val w2 = walk(WalkEntity.STATE_FINISHED)
        val plan = planner.createPlan(fields)
        val north = planner.addSection(plan, "North", "wheat", "cash_crop", w1)
        val south = planner.addSection(plan, "South", "mustard", "cash_crop", w2)
        val overlap = """{"error":"section_overlap","message":"Overlaps another section",""" +
            """"overlaps":[{"section_id":"$south","name":"North","overlap_m2":150.0}]}"""
        answer = { r ->
            if (r.path == "/api/plans/$plan/sections" && bodies.last().contains(north)) {
                MockResponse().setResponseCode(422).setBody(overlap)
            } else {
                ok()
            }
        }
        val sownNorth = planner.recordEvent(plan, north, "sown", Instant.parse("2026-11-03T03:30:00Z"), null)
        val sownSouth = planner.recordEvent(plan, south, "sown", Instant.parse("2026-11-03T03:30:00Z"), null)
        env.engine.runOnce()

        assertEquals(OutboxEntity.STATE_REFUSED, stateOf(seqOf(north)))
        assertEquals(overlap, row(seqOf(north)).lastErrorJson) // details kept for the screen
        assertEquals(OutboxEntity.STATE_BLOCKED, stateOf(seqOf(sownNorth)))
        assertTrue(row(seqOf(sownNorth)).lastErrorJson!!.contains("section_add_refused"))
        assertEquals(OutboxEntity.STATE_DONE, stateOf(seqOf(sownSouth)))
        // never resent by itself
        val before = sent.size
        env.engine.runOnce(force = true)
        assertEquals(before, sent.size)
    }

    @Test
    fun discardingARefusedEditDiscardsItsHeldEdits() = runBlocking<Unit> {
        val w = walk(WalkEntity.STATE_FINISHED)
        val plan = planner.createPlan(fields)
        val section = planner.addSection(plan, "North", "wheat", "cash_crop", w)
        val ev = planner.recordEvent(plan, section, "sown", Instant.parse("2026-11-03T03:30:00Z"), null)
        planner.retractEvent(plan, section, ev)
        answer = { r -> if (r.path!!.endsWith("/sections")) MockResponse().setResponseCode(422).setBody("""{"error":"section_outside_farm","message":"x"}""") else ok() }
        env.engine.runOnce()
        val chain = planner.discard(seqOf(section), confirm = false)
        assertEquals(3, chain.size) // the section, its event and the retract
        planner.discard(seqOf(section))
        assertTrue(env.db.outboxDao().open().isEmpty())
    }

    @Test
    fun editsOnAFailedWalkAreHeld() = runBlocking<Unit> {
        val plan = planner.createPlan(fields)
        val w = walk(WalkEntity.STATE_REFUSED)
        val section = planner.addSection(plan, "North", "wheat", "cash_crop", w)
        env.engine.runOnce()
        assertEquals(OutboxEntity.STATE_BLOCKED, stateOf(seqOf(section)))
        assertTrue(row(seqOf(section)).lastErrorJson!!.contains("walk_refused"))
    }

    @Test
    fun lostAnswerAndServerErrorsAreRetriedWithTheSameBody() = runBlocking<Unit> {
        planner.createPlan(fields)
        var calls = 0
        answer = { if (++calls < 3) MockResponse().setResponseCode(503) else ok(200) }
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce())
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce(force = true))
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce(force = true))
        assertEquals(3, bodies.size)
        assertEquals(1, bodies.toSet().size) // same ID, same content each time
    }

    @Test
    fun idConflictIsRefused() = runBlocking<Unit> {
        val plan = planner.createPlan(fields)
        answer = { MockResponse().setResponseCode(409).setBody("""{"error":"id_conflict","message":"plan exists with other values"}""") }
        env.engine.runOnce()
        assertEquals(OutboxEntity.STATE_REFUSED, stateOf(seqOf(plan)))
    }

    @Test
    fun rejectedAdminTokenStopsTheQueue() = runBlocking<Unit> {
        val plan = planner.createPlan(fields)
        answer = { MockResponse().setResponseCode(401).setBody("""{"error":"unauthorized","message":"bad token"}""") }
        assertEquals(RunOutcome.Finished(StepResult.BLOCKED), env.engine.runOnce())
        assertEquals(TokenStatus.REJECTED, env.settings.current().adminTokenStatus)
        assertEquals(OutboxEntity.STATE_WAITING, stateOf(seqOf(plan)))
    }

    @Test
    fun planningGoesEvenWhenPointsAreBlocked() = runBlocking<Unit> {
        // no device token at all: the points and walk steps are blocked
        noDeviceToken()
        planner.createPlan(fields)
        env.engine.runOnce()
        assertEquals(listOf("POST /api/plans"), sent)
    }

    @Test
    fun farmBoundaryWaitsForTheFarm() = runBlocking<Unit> {
        noDeviceToken()
        val w = walk(WalkEntity.STATE_WAITING)
        planner.setFarm("Sandhu farm", "Asia/Kolkata")
        planner.setFarmBoundary(w)
        planner.createPlan(fields)
        env.engine.runOnce()
        assertEquals(listOf("PUT /api/farm"), sent) // the boundary waits for its walk, the plan for the boundary
        env.db.walkDao().settle(w, WalkEntity.STATE_FINISHED, "{}", null)
        env.engine.runOnce(force = true)
        assertEquals(listOf("PUT /api/farm", "POST /api/farm/boundaries", "POST /api/plans"), sent)
        assertEquals("farm boundary", env.db.walkDao().get(w)!!.usedFor)
    }

    @Test
    fun copiedSectionIdsMatchTheServer() {
        // worked out with Python: uuid.uuid5(uuid.UUID(newPlan), oldSection)
        val newPlan = "6f1c2d4e-8a5b-4c3d-9e7f-1a2b3c4d5e6f"
        val oldSection = "2b6e9f10-3c4d-4e5f-8a6b-7c8d9e0f1a2b"
        assertEquals("a1e3c4bb-828a-5913-984e-0218e10f5e8f", Uuid5.copiedSection(newPlan, oldSection))
        // RFC 4122 test vector: uuid5(NAMESPACE_DNS, "python.org")
        assertEquals(
            "886313e1-3b8a-5372-9b90-0c9aee199e5d",
            Uuid5.of(UUID.fromString("6ba7b810-9dad-11d1-80b4-00c04fd430c8"), "python.org").toString(),
        )
    }

    @Test
    fun eventForACopiedSectionWaitsForTheCopy() = runBlocking<Unit> {
        val source = "11111111-1111-4111-8111-111111111111"
        val copy = planner.copyPlan(source, fields.copy(agriculturalYear = "2027-28", name = "Rabi 2027"))
        val copiedSection = Uuid5.copiedSection(copy, "22222222-2222-4222-8222-222222222222")
        planner.recordEvent(copy, copiedSection, "planned", Instant.parse("2027-10-01T00:00:00Z"), null)
        answer = { r -> if (r.path!!.endsWith("/copy")) MockResponse().setResponseCode(503) else ok() }
        env.engine.runOnce()
        assertEquals(listOf("POST /api/plans/$source/copy"), sent) // the event did not jump ahead
        answer = { ok() }
        env.engine.runOnce(force = true)
        assertEquals("POST /api/sections/$copiedSection/events", sent.last())
    }
}
