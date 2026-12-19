package farm.farmtwin.app.data

import farm.farmtwin.app.ui.MapStyle
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test

class GeoTest {
    @Test
    fun distanceBackToTheStart() {
        val start = LatLon(30.7, 76.7)
        assertEquals(0.0, Geo.distanceM(start, start), 0.0)
        // 0.0001° of latitude is about 11.1 m
        assertEquals(11.12, Geo.distanceM(start, LatLon(30.7001, 76.7)), 0.02)
        // 100 m east at 30.7° N: 0.0001° of longitude is about 9.56 m
        assertEquals(95.6, Geo.distanceM(start, LatLon(30.7, 76.701)), 0.2)
    }

    @Test
    fun mapShapesAreGeoJsonInLonLatOrder() {
        val ring = listOf(LatLon(30.7, 76.7), LatLon(30.7, 76.8), LatLon(30.8, 76.8), LatLon(30.7, 76.7))
        val fc = Json.parseToJsonElement(MapStyle.polygons(listOf(ring))).jsonObject
        val coords = fc["features"]!!.jsonArray[0].jsonObject["geometry"]!!.jsonObject["coordinates"]!!.jsonArray[0].jsonArray
        assertEquals("76.8", coords[1].jsonArray[0].jsonPrimitive.content)
        assertEquals("30.7", coords[1].jsonArray[1].jsonPrimitive.content)
        // a ring with fewer than 3 points is not drawn
        val none = Json.parseToJsonElement(MapStyle.polygons(listOf(ring.take(2)))).jsonObject
        assertEquals(0, none["features"]!!.jsonArray.size)
        Json.parseToJsonElement(MapStyle.lineString(ring))
        Json.parseToJsonElement(MapStyle.points(ring))
    }

    @Test
    fun serverPolygonOuterRingIsRead() {
        val poly = Json.parseToJsonElement(
            """{"type":"Polygon","coordinates":[[[76.7,30.7],[76.8,30.7],[76.8,30.8],[76.7,30.7]]]}""",
        ).jsonObject
        assertEquals(LatLon(30.7, 76.8), WalkResult.outerRing(poly)[1])
    }
}
