package farm.farmtwin.app.sync

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy

/**
 * Plays `POST /api/device/points` like the real backend (spec gps-ingestion): a new id is
 * accepted, the same id with the same content is a duplicate, the same id with other content a
 * conflict. [beforeAnswer] can lose a response after storing, or fail before storing.
 */
class FakeServer : Dispatcher() {
    val stored = LinkedHashMap<String, JsonObject>()
    val acceptedCount = HashMap<String, Int>()
    val batches = mutableListOf<String>()
    var requestNo = 0
        private set

    /** Return a response to send instead of storing, or null to process normally. */
    var beforeStore: (Int) -> MockResponse? = { null }

    /** After storing: true loses the answer (the connection drops). */
    var loseAnswer: (Int) -> Boolean = { false }

    /** Ids to answer under `rejected` with this reason. */
    var reject: (JsonObject) -> String? = { null }

    /** Ids to leave out of every list. */
    var ignore: (JsonObject) -> Boolean = { false }

    override fun dispatch(request: RecordedRequest): MockResponse {
        val n = ++requestNo
        if (request.path == "/api/device/me") {
            return MockResponse().setBody("""{"device_id":"d","name":"Moto G45","server_time":"2026-12-18T10:00:00Z"}""")
        }
        val body = request.body.readUtf8()
        batches += body
        beforeStore(n)?.let { return it }
        val points = (Json.parseToJsonElement(body).jsonObject["points"] as JsonArray).map { it.jsonObject }
        val accepted = mutableListOf<String>()
        val duplicates = mutableListOf<String>()
        val conflicts = mutableListOf<String>()
        val rejected = mutableListOf<String>()
        for (p in points) {
            val id = p["id"]!!.jsonPrimitive.content
            if (ignore(p)) continue
            reject(p)?.let { reason ->
                rejected += """{"id":"$id","reason":"$reason"}"""
                continue
            }
            val old = stored[id]
            when {
                old == null -> {
                    stored[id] = p
                    acceptedCount[id] = (acceptedCount[id] ?: 0) + 1
                    accepted += "\"$id\""
                }
                old == p -> duplicates += "\"$id\""
                else -> conflicts += "\"$id\""
            }
        }
        if (loseAnswer(n)) return MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST)
        return MockResponse().setHeader("Content-Type", "application/json").setBody(
            """{"accepted":$accepted,"duplicates":$duplicates,"conflicts":$conflicts,""" +
                """"rejected":$rejected,"server_time":"2026-12-18T10:00:00.000Z"}""",
        )
    }

    fun recordedAtOf(batch: String): List<String> =
        (Json.parseToJsonElement(batch).jsonObject["points"] as JsonArray)
            .map { it.jsonObject["recorded_at"]!!.jsonPrimitive.content }
}
