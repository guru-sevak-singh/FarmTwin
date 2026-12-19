import type { FeatureCollection, Polygon } from 'geojson'
import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { useEffect, useRef, useState } from 'react'
import type { Section } from '../api/types'
import { STYLE_URL } from '../config'
import { statusOf } from '../lib/plans'
import { localFrame } from '../lib/projection'
import type { MachineView } from './machineNode'
import { FarmScene, type Place, type TrackView } from './scene'

maplibregl.setWorkerUrl(workerUrl)

export interface MapMachine extends MachineView {
  label: string
  note: string
}

export interface FarmMapProps {
  /** The farm's current boundary. */
  boundary: Polygon | null
  /** The chosen plan's boundary, when it is an older version. */
  olderBoundary: Polygon | null
  sections: Section[]
  selectedSection: string | null
  machines: MapMachine[]
  trails: Place[][]
  track: TrackView | null
  /** Track points that can be clicked. */
  trackPoints: (Place & { id: string })[]
  /** Changes when the view should move to the whole track. */
  fitTrack: number
  onSection: (id: string | null) => void
  onTrackPoint: (id: string) => void
}

const PLAIN_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#ecefe6' } }],
}
const INDIA: [number, number] = [78, 22]
/** No simplification, and tiles fine enough that rounding stays under 1 cm (design D5). */
const EXACT = { type: 'geojson', tolerance: 0, maxzoom: 20 } as const

function polygons(list: { polygon: Polygon; properties?: object }[]): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: list.map(({ polygon, properties }) => ({
      type: 'Feature',
      geometry: polygon,
      properties: { ...properties },
    })),
  }
}

function boundsOf(places: [number, number][]): maplibregl.LngLatBounds {
  const b = new maplibregl.LngLatBounds()
  for (const p of places) b.extend(p)
  return b
}

const ringOf = (p: Polygon) => (p.coordinates[0] ?? []) as [number, number][]

function middle(p: Polygon): [number, number] {
  return boundsOf(ringOf(p)).getCenter().toArray()
}

function addOverlays(map: maplibregl.Map): void {
  const empty = polygons([])
  for (const id of ['sections', 'older', 'farm'])
    if (!map.getSource(id)) map.addSource(id, { ...EXACT, data: empty })
  if (map.getLayer('sections-fill')) return
  map.addLayer({
    id: 'sections-fill',
    type: 'fill',
    source: 'sections',
    paint: { 'fill-color': ['get', 'colour'], 'fill-opacity': ['case', ['get', 'chosen'], 0.75, 0.5] },
  })
  map.addLayer({
    id: 'sections-line',
    type: 'line',
    source: 'sections',
    paint: { 'line-color': '#1f2937', 'line-width': ['case', ['get', 'chosen'], 4, 1.5] },
  })
  map.addLayer({
    id: 'older-line',
    type: 'line',
    source: 'older',
    paint: { 'line-color': '#7c3aed', 'line-width': 3, 'line-dasharray': [2, 1.5] },
  })
  map.addLayer({
    id: 'farm-line',
    type: 'line',
    source: 'farm',
    paint: { 'line-color': '#14532d', 'line-width': 4 },
  })
}

export function FarmMap(props: FarmMapProps) {
  const { boundary, olderBoundary, sections, selectedSection, machines, trails, track } = props
  const { trackPoints, fitTrack } = props
  const box = useRef<HTMLDivElement>(null)
  const latest = useRef(props)
  useEffect(() => {
    latest.current = props
  })
  const sceneOf = useRef<FarmScene | null>(null)
  // Kept between updates, because the 3D layer moves each label along with its model.
  const machineLabels = useRef(new Map<string, maplibregl.Marker>())
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [scene, setScene] = useState<FarmScene | null>(null)
  const [styleCount, setStyleCount] = useState(0)
  const [problem, setProblem] = useState<string | null>(null)

  // --- the map itself, once ----------------------------------------------------------
  useEffect(() => {
    let m: maplibregl.Map
    try {
      m = new maplibregl.Map({
        container: box.current!,
        style: PLAIN_STYLE,
        center: INDIA,
        zoom: 4,
        pitch: 50,
        maxPitch: 75,
        maxZoom: 23,
        attributionControl: { compact: false }, // the background brings its own credits
        canvasContextAttributes: { antialias: true },
      })
    } catch {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- the map can only fail here
      setProblem('This browser cannot draw the 3D map (WebGL 2 is needed). The lists still work.')
      return
    }
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right')
    m.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-right')
    m.on('style.load', () => {
      addOverlays(m)
      setStyleCount((n) => n + 1)
    })
    m.on('error', (e) => console.warn('Map:', e.error?.message ?? 'error'))
    m.on('click', (e) => {
      const { trackPoints, onTrackPoint, onSection } = latest.current
      const layer = m.getLayer('farmtwin-3d') ? sceneOf.current : null
      const hit = layer?.pick(trackPoints, e.point.x, e.point.y)
      if (hit) return onTrackPoint(hit.id)
      const found = m.getLayer('sections-fill')
        ? m.queryRenderedFeatures(e.point, { layers: ['sections-fill'] })[0]
        : undefined
      onSection((found?.properties.id as string | undefined) ?? null)
    })
    setMap(m)

    // The background is an extra: the farm is drawn first, on a plain one.
    const stop = new AbortController()
    const limit = setTimeout(() => stop.abort(), 15_000)
    fetch(STYLE_URL, { signal: stop.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((style) => m.setStyle(style as maplibregl.StyleSpecification, { diff: false }))
      .catch(() => {
        if (!removed) setProblem('The map background could not be loaded. The farm is still shown.')
      })
      .finally(() => clearTimeout(limit))
    let removed = false
    return () => {
      removed = true
      stop.abort()
      m.remove()
      setMap(null)
      setScene(null)
    }
  }, [])

  // --- the 3D layer, measured from one origin -----------------------------------------
  const start: [number, number] | null = boundary
    ? middle(boundary)
    : machines[0]
      ? [machines[0].lon, machines[0].lat]
      : trackPoints[0]
        ? [trackPoints[0].lon, trackPoints[0].lat]
        : null
  const boundaryKey = boundary ? start!.join() : start ? 'first position' : ''
  const startRef = useRef(start)
  useEffect(() => {
    startRef.current = start
  })
  useEffect(() => {
    if (!map || !styleCount || !boundaryKey) return
    const [lon, lat] = startRef.current!
    const s = new FarmScene(localFrame(lon, lat))
    s.onPlace = (id, lngLat, lift) =>
      machineLabels.current.get(id)?.setLngLat(lngLat).setOffset([0, -lift])
    map.addLayer(s)
    sceneOf.current = s
    setScene(s)
    return () => {
      sceneOf.current = null
      if (map.style && map.getLayer(s.id)) map.removeLayer(s.id)
    }
  }, [map, styleCount, boundaryKey])

  useEffect(() => scene?.setMachines(machines), [scene, machines])
  useEffect(() => scene?.setTrails(trails), [scene, trails])
  useEffect(() => scene?.setTrack(track), [scene, track])

  // --- land --------------------------------------------------------------------------
  useEffect(() => {
    if (!map || !styleCount) return
    const set = (id: string, data: FeatureCollection) =>
      (map.getSource(id) as maplibregl.GeoJSONSource | undefined)?.setData(data)
    set('farm', polygons(boundary ? [{ polygon: boundary }] : []))
    set('older', polygons(olderBoundary ? [{ polygon: olderBoundary }] : []))
    set(
      'sections',
      polygons(
        sections.map((s) => ({
          polygon: s.boundary.polygon,
          properties: {
            id: s.id,
            colour: statusOf(s.current_status?.status).colour,
            chosen: s.id === selectedSection,
          },
        })),
      ),
    )
  }, [map, styleCount, boundary, olderBoundary, sections, selectedSection])

  // --- labels (plain HTML, so they also work without the background's fonts) ------------
  useEffect(() => {
    if (!map) return
    const labels = sections.map((s) => {
      const el = document.createElement('div')
      el.className = 'map-label section-label'
      el.textContent = `${s.name || s.crop} · ${statusOf(s.current_status?.status).label}`
      return new maplibregl.Marker({ element: el })
        .setLngLat(middle(s.boundary.polygon))
        .addTo(map)
    })
    return () => labels.forEach((l) => l.remove())
  }, [map, sections])

  useEffect(() => {
    const labels = machineLabels.current
    if (!map) return
    return () => {
      labels.forEach((l) => l.remove())
      labels.clear()
    }
  }, [map])
  useEffect(() => {
    if (!map) return
    const labels = machineLabels.current
    for (const [id, label] of labels)
      if (!machines.some((m) => m.id === id)) {
        label.remove()
        labels.delete(id)
      }
    for (const m of machines) {
      let label = labels.get(m.id)
      if (!label) {
        const element = document.createElement('div')
        label = new maplibregl.Marker({ element, anchor: 'bottom', offset: [0, -34] })
          .setLngLat([m.lon, m.lat])
          .addTo(map)
        labels.set(m.id, label)
      } else if (!scene) label.setLngLat([m.lon, m.lat])
      const el = label.getElement()
      // One by one: MapLibre keeps classes of its own on this element.
      el.classList.add('map-label', 'machine-label')
      el.classList.toggle('live', m.live)
      el.classList.toggle('old', !m.live)
      const name = document.createElement('strong')
      name.textContent = m.label
      el.replaceChildren(name, ` ${m.note}`)
    }
  }, [map, scene, machines])

  // --- where to look -----------------------------------------------------------------
  const showFarm = (animate: boolean) => {
    if (!map || !start) return
    const ring = boundary ? ringOf(boundary) : [start]
    map.fitBounds(boundsOf(ring), { padding: 60, maxZoom: 19, animate, pitch: 50, bearing: 0 })
  }
  const showFarmRef = useRef(showFarm)
  useEffect(() => {
    showFarmRef.current = showFarm
  })
  useEffect(() => {
    if (map && boundaryKey) showFarmRef.current(false)
  }, [map, boundaryKey])
  useEffect(() => {
    const points = latest.current.trackPoints
    if (!map || !fitTrack || points.length === 0) return
    map.fitBounds(boundsOf(points.map((p) => [p.lon, p.lat])), { padding: 60, maxZoom: 19 })
  }, [map, fitTrack])

  return (
    <div className="map">
      <div ref={box} className="map-canvas" />
      {problem && <p className="map-problem" role="status">{problem}</p>}
      <button className="whole-farm" onClick={() => showFarm(true)} disabled={!start}>
        Whole farm
      </button>
    </div>
  )
}
