package farm.farmtwin.app.sync

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.data.WalkResult
import farm.farmtwin.app.testPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Task 1.3 (spec phone-boundary-walk, design D2): finishing walks on the server. */
@RunWith(RobolectricTestRunner::class)
class WalkFinishTest {
    private val env = TestEnv()
    private val points = FakeServer()

    /** point_count of each finish request, in order. */
    private val finishes = mutableListOf<Int>()
    private val finishAuth = mutableListOf<String?>()
    private var answer: (Int) -> MockResponse = { ok() }

    private fun ok() = MockResponse().setResponseCode(200).setBody(RESULT)

    init {
        env.server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val path = request.path!!
                if (!path.endsWith("/finish")) return points.dispatch(request)
                val body = Json.parseToJsonElement(request.body.readUtf8()).jsonObject
                finishes += body["point_count"]!!.jsonPrimitive.int
                finishAuth += request.getHeader("Authorization")
                return answer(finishes.size)
            }
        }
    }

    @After
    fun tearDown() = env.close()

    /** A WAITING walk with [n] points, as "Finish walk" leaves it. */
    private suspend fun waitingWalk(n: Int, id: String = "11111111-1111-4111-8111-111111111111"): String {
        env.tokens.save(TokenKind.DEVICE, "ftd_device")
        env.settings.setDeviceTokenStatus(TokenStatus.OK)
        env.db.walkDao().insert(WalkEntity(id = id, startedAtMs = 0, state = WalkEntity.STATE_ACTIVE))
        withContext(Dispatchers.IO) { env.dao.insertAll(List(n) { testPoint(it).copy(walkId = id) }) }
        env.db.walkDao().markWaiting(id, 1, n)
        return id
    }

    private suspend fun walk(id: String) = env.db.walkDao().get(id)!!

    @Test
    fun finishedAfterEveryPointIsUploadedWithTheDeviceToken() = runBlocking<Unit> {
        val id = waitingWalk(300)
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce())
        assertEquals(listOf(300), finishes)
        assertEquals(listOf<String?>("Bearer ftd_device"), finishAuth)
        assertEquals(300, points.stored.size) // all points went first
        val w = walk(id)
        assertEquals(WalkEntity.STATE_FINISHED, w.state)
        assertEquals(RESULT, w.resultJson)
    }

    @Test
    fun oneRejectedPointOf300Sends299() = runBlocking<Unit> {
        val id = waitingWalk(300)
        var first = true
        points.reject = { if (first) "lat out of range".also { first = false } else null }
        env.engine.runOnce()
        assertEquals(listOf(299), finishes)
        assertEquals(WalkEntity.STATE_FINISHED, walk(id).state)
    }

    @Test
    fun noFinishWhileAnyWalkPointIsUnsent() = runBlocking<Unit> {
        val id = waitingWalk(10)
        points.beforeStore = { MockResponse().setResponseCode(503) }
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce())
        assertTrue(finishes.isEmpty())
        assertEquals(WalkEntity.STATE_WAITING, walk(id).state)
    }

    @Test
    fun walkIncompleteKeepsWaitingThenFinishes() = runBlocking<Unit> {
        val id = waitingWalk(300)
        answer = { n ->
            if (n == 1) {
                MockResponse().setResponseCode(409)
                    .setBody("""{"error":"walk_incomplete","message":"Stored 200 of 300","stored":200,"expected":300}""")
            } else {
                ok()
            }
        }
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce())
        assertEquals(WalkEntity.STATE_WAITING, walk(id).state)
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce(force = true))
        assertEquals(listOf(300, 300), finishes) // the same finish, repeated safely
        assertEquals(WalkEntity.STATE_FINISHED, walk(id).state)
    }

    @Test
    fun serverErrorsAreRetried() = runBlocking<Unit> {
        val id = waitingWalk(5)
        answer = { n ->
            when (n) {
                1 -> MockResponse().setResponseCode(503)
                2 -> MockResponse().setResponseCode(504)
                else -> ok()
            }
        }
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce())
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce(force = true))
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce(force = true))
        assertEquals(WalkEntity.STATE_FINISHED, walk(id).state)
    }

    @Test
    fun figureEightIsRefusedWithTheCrossingKept() = runBlocking<Unit> {
        val id = waitingWalk(50)
        val body = """{"error":"walk_self_intersecting","message":"The walk crosses itself",""" +
            """"location":{"lat":30.70001,"lon":76.70002}}"""
        answer = { MockResponse().setResponseCode(422).setBody(body) }
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce())
        val w = walk(id)
        assertEquals(WalkEntity.STATE_REFUSED, w.state)
        assertEquals(body, w.errorJson)
        val r = WalkResult.error(w.errorJson)!!
        assertEquals("walk_self_intersecting", r.error)
        assertEquals(30.70001, r.crossing!!.lat, 0.0)
        // never retried
        env.engine.runOnce(force = true)
        assertEquals(1, finishes.size)
    }

    @Test
    fun otherClientErrorFailsTheWalk() = runBlocking<Unit> {
        val id = waitingWalk(5)
        answer = {
            MockResponse().setResponseCode(409)
                .setBody("""{"error":"walk_count_mismatch","message":"The server has 6 points for this walk"}""")
        }
        env.engine.runOnce()
        val w = walk(id)
        assertEquals(WalkEntity.STATE_FAILED, w.state)
        assertEquals("walk_count_mismatch", WalkResult.error(w.errorJson)!!.error)
    }

    @Test
    fun aWalkWithNoCountablePointsFails() = runBlocking<Unit> {
        val id = waitingWalk(3)
        points.reject = { "bad" }
        env.engine.runOnce()
        assertTrue(finishes.isEmpty())
        assertEquals(WalkEntity.STATE_FAILED, walk(id).state)
    }

    @Test
    fun resultIsReadFromTheServerAnswer() {
        val r = WalkResult.parse(RESULT)!!
        assertEquals(4046.86, r.areas.getValue("m2"), 0.0)
        assertEquals(1.0, r.areas.getValue("acres"), 0.0)
        assertNull(r.areas["bigha"])
        assertEquals(300, r.total)
        assertEquals(297, r.clean)
        assertEquals(3, r.flagged)
        assertEquals(5, r.ring.size)
    }

    companion object {
        val RESULT = """{"walk_id":"11111111-1111-4111-8111-111111111111",""" +
            """"polygon":{"type":"Polygon","coordinates":[[[76.7,30.7],[76.7006,30.7],[76.7006,30.7006],[76.7,30.7006],[76.7,30.7]]]},""" +
            """"area":{"m2":4046.86,"hectares":0.404686,"acres":1.0,"killa":1.0},""" +
            """"points":{"total":300,"clean":297,"flagged":3},"finished_at":"2026-12-18T10:00:00Z"}"""
    }
}
