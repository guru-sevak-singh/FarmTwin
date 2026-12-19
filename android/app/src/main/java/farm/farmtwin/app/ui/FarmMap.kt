package farm.farmtwin.app.ui

import android.graphics.Color
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import farm.farmtwin.app.R
import farm.farmtwin.app.data.LatLon
import org.maplibre.android.MapLibre
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.android.style.layers.CircleLayer
import org.maplibre.android.style.layers.FillLayer
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.PropertyFactory
import org.maplibre.android.style.sources.GeoJsonSource

/** What to draw on top of the map. All shapes come from the phone's points or the server's JSON. */
data class MapShapes(
    /** A walked path, in order. */
    val path: List<LatLon> = emptyList(),
    /** Server polygons' outer rings (a walk result, the farm boundary, sections). */
    val polygons: List<List<LatLon>> = emptyList(),
    /** Points to mark: a path's start, a crossing. */
    val markers: List<LatLon> = emptyList(),
    /** Keep the newest path point in view (a live walk); otherwise everything is framed once. */
    val follow: Boolean = false,
)

/**
 * MapLibre Native with OpenFreeMap's OpenStreetMap style (design D5): free, open source, no
 * key, no Google. The shapes are GeoJSON layers on top, so when tiles can't load (offline)
 * the map falls back to a plain background and the shapes still draw.
 */
object MapStyle {
    /** One constant, so another OSM-based source can replace it. */
    const val STYLE_URL = "https://tiles.openfreemap.org/styles/liberty"

    /** Used when the style can't be loaded: no tiles, just a background. */
    const val OFFLINE_STYLE = """{"version":8,"sources":{},"layers":[""" +
        """{"id":"background","type":"background","paint":{"background-color":"#ECEFE6"}}]}"""

    fun lineString(points: List<LatLon>): String =
        """{"type":"Feature","properties":{},"geometry":{"type":"LineString","coordinates":${coords(points)}}}"""

    fun polygons(rings: List<List<LatLon>>): String =
        """{"type":"FeatureCollection","features":[""" + rings.filter { it.size >= 3 }.joinToString(",") {
            """{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[${coords(it)}]}}"""
        } + "]}"

    fun points(points: List<LatLon>): String =
        """{"type":"FeatureCollection","features":[""" + points.joinToString(",") {
            """{"type":"Feature","properties":{},"geometry":{"type":"Point","coordinates":[${it.lon},${it.lat}]}}"""
        } + "]}"

    private fun coords(points: List<LatLon>) = points.joinToString(",", "[", "]") { "[${it.lon},${it.lat}]" }
}

@Composable
fun FarmMap(shapes: MapShapes, modifier: Modifier = Modifier.fillMaxWidth().height(320.dp)) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var map by remember { mutableStateOf<MapLibreMap?>(null) }
    var style by remember { mutableStateOf<Style?>(null) }
    var offline by remember { mutableStateOf(false) }
    var fitted by remember { mutableStateOf(false) }

    val view = remember {
        MapLibre.getInstance(context)
        MapView(context).apply {
            onCreate(null)
            addOnDidFailLoadingMapListener {
                // no network or no tile server: draw the shapes on a plain background
                offline = true
                map?.setStyle(Style.Builder().fromJson(MapStyle.OFFLINE_STYLE)) { style = addShapeLayers(it) }
            }
            getMapAsync { m ->
                map = m
                m.uiSettings.isRotateGesturesEnabled = false
                m.setStyle(Style.Builder().fromUri(MapStyle.STYLE_URL)) { style = addShapeLayers(it) }
            }
        }
    }

    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> view.onStart()
                Lifecycle.Event.ON_RESUME -> view.onResume()
                Lifecycle.Event.ON_PAUSE -> view.onPause()
                Lifecycle.Event.ON_STOP -> view.onStop()
                else -> Unit
            }
        }
        lifecycle.addObserver(observer)
        if (lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) view.onStart()
        if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) view.onResume()
        onDispose {
            lifecycle.removeObserver(observer)
            view.onPause()
            view.onStop()
            view.onDestroy()
        }
    }

    LaunchedEffect(style, shapes) {
        val s = style ?: return@LaunchedEffect
        val m = map ?: return@LaunchedEffect
        s.getSourceAs<GeoJsonSource>(SRC_PATH)?.setGeoJson(
            if (shapes.path.size >= 2) MapStyle.lineString(shapes.path) else MapStyle.points(emptyList()),
        )
        s.getSourceAs<GeoJsonSource>(SRC_POLYGONS)?.setGeoJson(MapStyle.polygons(shapes.polygons))
        s.getSourceAs<GeoJsonSource>(SRC_MARKERS)?.setGeoJson(MapStyle.points(shapes.markers))
        // A live path follows the newest point; a finished shape is fitted once.
        val all = shapes.path + shapes.polygons.flatten() + shapes.markers
        if (shapes.follow && shapes.path.isNotEmpty()) {
            val last = shapes.path.last()
            m.moveCamera(CameraUpdateFactory.newLatLngZoom(LatLng(last.lat, last.lon), FOLLOW_ZOOM))
        } else if (!fitted && all.isNotEmpty()) {
            fitted = true
            if (all.distinct().size == 1) {
                m.moveCamera(CameraUpdateFactory.newLatLngZoom(LatLng(all[0].lat, all[0].lon), FOLLOW_ZOOM))
            } else {
                val b = LatLngBounds.Builder().apply { all.forEach { include(LatLng(it.lat, it.lon)) } }.build()
                m.moveCamera(CameraUpdateFactory.newLatLngBounds(b, 60))
                if (m.cameraPosition.zoom > MAX_FIT_ZOOM) m.moveCamera(CameraUpdateFactory.zoomTo(MAX_FIT_ZOOM))
            }
        }
    }

    Box(modifier) {
        AndroidView(factory = { view }, modifier = Modifier.matchParentSize())
        Text(
            text = stringResource(if (offline) R.string.map_offline else R.string.map_attribution),
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .background(androidx.compose.ui.graphics.Color.White.copy(alpha = 0.8f))
                .padding(horizontal = 4.dp, vertical = 2.dp),
            color = androidx.compose.ui.graphics.Color.Black,
        )
    }
}

private const val SRC_PATH = "farmtwin-path"
private const val SRC_POLYGONS = "farmtwin-polygons"
private const val SRC_MARKERS = "farmtwin-markers"
private const val FOLLOW_ZOOM = 18.0
private const val MAX_FIT_ZOOM = 19.0

private fun addShapeLayers(style: Style): Style {
    style.addSource(GeoJsonSource(SRC_POLYGONS, MapStyle.polygons(emptyList())))
    style.addSource(GeoJsonSource(SRC_PATH, MapStyle.points(emptyList())))
    style.addSource(GeoJsonSource(SRC_MARKERS, MapStyle.points(emptyList())))
    style.addLayer(
        FillLayer("farmtwin-fill", SRC_POLYGONS).withProperties(
            PropertyFactory.fillColor(Color.parseColor("#2E7D32")),
            PropertyFactory.fillOpacity(0.25f),
        ),
    )
    style.addLayer(
        LineLayer("farmtwin-outline", SRC_POLYGONS).withProperties(
            PropertyFactory.lineColor(Color.parseColor("#1B5E20")),
            PropertyFactory.lineWidth(3f),
        ),
    )
    style.addLayer(
        LineLayer("farmtwin-path-line", SRC_PATH).withProperties(
            PropertyFactory.lineColor(Color.parseColor("#1565C0")),
            PropertyFactory.lineWidth(4f),
        ),
    )
    style.addLayer(
        CircleLayer("farmtwin-markers-dot", SRC_MARKERS).withProperties(
            PropertyFactory.circleColor(Color.parseColor("#C62828")),
            PropertyFactory.circleRadius(7f),
            PropertyFactory.circleStrokeColor(Color.WHITE),
            PropertyFactory.circleStrokeWidth(2f),
        ),
    )
    return style
}
