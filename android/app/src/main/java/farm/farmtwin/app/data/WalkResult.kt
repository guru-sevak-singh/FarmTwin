package farm.farmtwin.app.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

data class LatLon(val lat: Double, val lon: Double)

/**
 * The server's answers about a walk, read from the JSON stored as is (design D2). Areas are
 * the server's, in every unit it sends; the phone never computes an area.
 */
object WalkResult {
    /** A finished walk: the polygon's outer ring, areas by unit, and point counts. */
    data class Finished(
        val ring: List<LatLon>,
        val areas: Map<String, Double>,
        val total: Int,
        val clean: Int,
        val flagged: Int,
        val finishedAt: String?,
    )

    /** A refused or failed walk: the server's code and message, and a crossing if any. */
    data class Refusal(val error: String, val message: String, val crossing: LatLon?)

    private val json = Json { ignoreUnknownKeys = true }

    fun parse(text: String?): Finished? = text?.let {
        runCatching {
            val o = json.parseToJsonElement(it).jsonObject
            val pts = o["points"]!!.jsonObject
            Finished(
                ring = outerRing(o["polygon"]!!.jsonObject),
                areas = o["area"]!!.jsonObject.mapValues { (_, v) -> v.jsonPrimitive.double },
                total = pts["total"]!!.jsonPrimitive.int,
                clean = pts["clean"]!!.jsonPrimitive.int,
                flagged = pts["flagged"]!!.jsonPrimitive.int,
                finishedAt = o["finished_at"]?.jsonPrimitive?.content,
            )
        }.getOrNull()
    }

    fun error(text: String?): Refusal? = text?.let {
        runCatching {
            val o = json.parseToJsonElement(it).jsonObject
            val loc = (o["location"] as? JsonObject)?.let { l ->
                val lat = l["lat"]?.jsonPrimitive?.doubleOrNull
                val lon = l["lon"]?.jsonPrimitive?.doubleOrNull
                if (lat != null && lon != null) LatLon(lat, lon) else null
            }
            Refusal(
                error = o["error"]?.jsonPrimitive?.content ?: "error",
                message = o["message"]?.jsonPrimitive?.content.orEmpty(),
                crossing = loc,
            )
        }.getOrNull()
    }

    /** GeoJSON Polygon: coordinates[0] is the outer ring of [lon, lat] pairs. */
    fun outerRing(polygon: JsonObject): List<LatLon> =
        (polygon["coordinates"] as JsonArray)[0].jsonArray.map { p ->
            val a = p.jsonArray
            LatLon(lat = a[1].jsonPrimitive.double, lon = a[0].jsonPrimitive.double)
        }
}
