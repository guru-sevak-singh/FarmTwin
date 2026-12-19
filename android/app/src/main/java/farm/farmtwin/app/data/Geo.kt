package farm.farmtwin.app.data

import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

object Geo {
    private const val EARTH_RADIUS_M = 6_371_008.8 // mean radius (IUGG)

    /**
     * Great-circle distance in metres. Only for the walk screen's "back to the start" hint;
     * over a few hundred metres it is within 0.5 % of the ellipsoid. Areas and shapes are
     * always the server's (spec phone-boundary-walk).
     */
    fun distanceM(a: LatLon, b: LatLon): Double {
        val p1 = Math.toRadians(a.lat)
        val p2 = Math.toRadians(b.lat)
        val dp = p2 - p1
        val dl = Math.toRadians(b.lon - a.lon)
        val h = sin(dp / 2) * sin(dp / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2)
        return 2 * EARTH_RADIUS_M * asin(sqrt(h.coerceIn(0.0, 1.0)))
    }
}
