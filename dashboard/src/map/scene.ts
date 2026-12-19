/**
 * The three.js layer inside the MapLibre map (design D4, D5): machines, accuracy circles,
 * trails and tracks, all on flat ground in metres from one origin.
 */
import type { CustomLayerInterface, Map as MapLibreMap } from 'maplibre-gl'
import * as THREE from 'three'
import { LineMaterial } from 'three/addons/lines/LineMaterial.js'
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js'
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js'
import { type LocalFrame, toLocal } from '../lib/projection'
import { MachineNode, type MachineView } from './machineNode'
import { ModelKit } from './models'

export interface Place {
  lon: number
  lat: number
}

export interface TrackView {
  lines: Place[][]
  /** Drawn as their own marks; empty in the clean view. */
  flagged: Place[]
  selected: Place | null
}

const COLOUR = { trail: 0xd6281f, track: 0x1256c4, flagged: 0xb3007d }

function ringTexture(): THREE.Texture {
  const c = document.createElement('canvas')
  c.width = c.height = 32
  const g = c.getContext('2d')
  if (g) {
    g.lineWidth = 6
    g.strokeStyle = '#fff'
    g.beginPath()
    g.moveTo(6, 6)
    g.lineTo(26, 26)
    g.moveTo(26, 6)
    g.lineTo(6, 26)
    g.stroke()
  }
  return new THREE.CanvasTexture(c)
}

/** Pairs of neighbours along each line; a line of one point becomes a dot. */
export function segmentPositions(frame: LocalFrame, lines: Place[][]): Float32Array {
  const out: number[] = []
  for (const line of lines) {
    const p = line.map((q) => toLocal(frame, q.lon, q.lat))
    if (p.length === 1) p.push(p[0]!)
    for (let i = 1; i < p.length; i++) out.push(...p[i - 1]!, 0, ...p[i]!, 0)
  }
  return new Float32Array(out)
}

export class FarmScene implements CustomLayerInterface {
  readonly id = 'farmtwin-3d'
  readonly type = 'custom'
  readonly renderingMode = '3d'

  private scene = new THREE.Scene()
  private camera = new THREE.PerspectiveCamera()
  private renderer: THREE.WebGLRenderer | null = null
  private map: MapLibreMap | null = null
  private nodes = new Map<string, MachineNode>()
  private kit = new ModelKit()
  /** Told where each model is drawn, so that its label can stay with it. */
  onPlace: (id: string, lngLat: [number, number], liftPx: number) => void = () => {}
  private trail = this.line(COLOUR.trail, 4)
  private track = this.line(COLOUR.track, 4)
  private flagged: THREE.Points
  private selected: THREE.Points
  /** Farm metres → clip space of the last frame, in 64-bit. */
  private clip = new THREE.Matrix4()

  constructor(private readonly frame: LocalFrame) {
    this.camera.matrixAutoUpdate = false
    this.camera.matrixWorldAutoUpdate = false
    const sun = new THREE.DirectionalLight(0xfff4de, 3.4)
    sun.position.set(-40, -60, 100)
    const sky = new THREE.HemisphereLight(0xffffff, 0xb8a88c, 3)
    sky.position.set(0, 0, 1)
    this.scene.add(sky, sun)
    this.flagged = this.marks(COLOUR.flagged, 12, ringTexture())
    this.selected = this.marks(0x111111, 14, null)
    this.scene.add(this.trail, this.track, this.flagged, this.selected)
  }

  // --- what to show ------------------------------------------------------------------

  setMachines(views: MachineView[]): void {
    const now = performance.now()
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    const kinds = new Map(views.map((v) => [v.id, v.kind]))
    for (const [id, node] of this.nodes)
      if (kinds.get(id) !== node.kind) {
        this.scene.remove(node.model.group, node.ring)
        node.dispose()
        this.nodes.delete(id)
      }
    for (const view of views) {
      const node = this.nodes.get(view.id)
      if (node) {
        node.show(view, now, still)
        continue
      }
      const added = new MachineNode(view, this.kit, this.frame, now)
      this.nodes.set(view.id, added)
      this.scene.add(added.model.group, added.ring)
    }
    this.map?.triggerRepaint()
  }

  setTrails(lines: Place[][]): void {
    this.setLines(this.trail, lines)
  }

  setTrack(view: TrackView | null): void {
    this.setLines(this.track, view?.lines ?? [])
    this.setMarks(this.flagged, view?.flagged ?? [])
    this.setMarks(this.selected, view?.selected ? [view.selected] : [])
  }

  /** The place nearest to a screen position, if any is within `reach` pixels. */
  pick<T extends Place>(places: T[], x: number, y: number, reach = 12): T | null {
    if (!this.map) return null
    const { clientWidth: w, clientHeight: h } = this.map.getCanvas()
    const at = new THREE.Vector4()
    let best: T | null = null
    let bestDistance = reach
    for (const p of places) {
      at.set(...toLocal(this.frame, p.lon, p.lat), 0, 1).applyMatrix4(this.clip)
      if (at.w <= 0) continue // behind the camera
      const d = Math.hypot(((at.x / at.w + 1) / 2) * w - x, ((1 - at.y / at.w) / 2) * h - y)
      if (d < bestDistance) [best, bestDistance] = [p, d]
    }
    return best
  }

  // --- MapLibre's custom layer -------------------------------------------------------

  onAdd = (map: MapLibreMap, gl: WebGL2RenderingContext): void => {
    this.map = map
    this.renderer = new THREE.WebGLRenderer({ canvas: map.getCanvas(), context: gl })
    this.renderer.autoClear = false
  }

  onRemove = (): void => {
    for (const node of this.nodes.values()) node.dispose()
    this.nodes.clear()
    this.kit.dispose()
    this.renderer?.dispose()
    this.renderer = null
    this.map = null
  }

  render: CustomLayerInterface['render'] = (_gl, args) => {
    const { renderer, map } = this
    if (!renderer || !map) return
    const { origin, unitsPerMetre: s } = this.frame
    // 64-bit all the way: only the product, already relative to the farm, becomes 32-bit.
    this.clip
      .fromArray(args.defaultProjectionData.mainMatrix)
      .multiply(new THREE.Matrix4().makeTranslation(origin.x, origin.y, 0))
      .multiply(new THREE.Matrix4().makeScale(s, -s, s))
    // Split into projection and view, so three.js can cut lines that pass behind the camera.
    this.camera.projectionMatrix.fromArray(args.projectionMatrix as ArrayLike<number> as number[])
    this.camera.projectionMatrixInverse.copy(this.camera.projectionMatrix).invert()
    this.camera.matrixWorldInverse.multiplyMatrices(this.camera.projectionMatrixInverse, this.clip)
    this.camera.matrixWorld.copy(this.camera.matrixWorldInverse).invert()

    const canvas = map.getCanvas()
    for (const l of [this.trail, this.track])
      l.material.resolution.set(canvas.clientWidth, canvas.clientHeight)
    const metresPerPixel = 1 / (512 * 2 ** map.getZoom() * s)
    const now = performance.now()
    let moving = false
    for (const [id, node] of this.nodes) {
      if (node.step(now, metresPerPixel)) moving = true
      this.onPlace(id, node.place(), node.labelLift(metresPerPixel, map.getPitch()))
    }
    renderer.resetState()
    renderer.render(this.scene, this.camera)
    if (moving) map.triggerRepaint()
  }

  // --- helpers -----------------------------------------------------------------------

  private line(color: number, linewidth: number): LineSegments2 {
    // Drawn first and without depth: the ground never hides parts of a line, machines do.
    const material = new LineMaterial({ color, linewidth, depthTest: false, depthWrite: false })
    const line = new LineSegments2(new LineSegmentsGeometry(), material)
    line.frustumCulled = false
    line.renderOrder = -1
    line.visible = false
    return line
  }

  private setLines(line: LineSegments2, lines: Place[][]): void {
    const positions = segmentPositions(this.frame, lines)
    line.geometry.dispose()
    line.geometry = new LineSegmentsGeometry()
    if (positions.length) line.geometry.setPositions(positions)
    line.visible = positions.length > 0
    this.map?.triggerRepaint()
  }

  private marks(color: number, size: number, map: THREE.Texture | null): THREE.Points {
    const material = new THREE.PointsMaterial({
      color,
      size: size * devicePixelRatio,
      sizeAttenuation: false,
      map,
      transparent: true,
      depthTest: false,
    })
    const points = new THREE.Points(new THREE.BufferGeometry(), material)
    points.frustumCulled = false
    points.renderOrder = 1
    return points
  }

  private setMarks(points: THREE.Points, places: Place[]): void {
    const positions = places.flatMap((p) => [...toLocal(this.frame, p.lon, p.lat), 0])
    points.geometry.dispose()
    points.geometry = new THREE.BufferGeometry()
    points.geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
    points.visible = places.length > 0
    this.map?.triggerRepaint()
  }
}
