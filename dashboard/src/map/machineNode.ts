/** One machine on the map: where its model is drawn now, and the way it still has to go. */
import * as THREE from 'three'
import type { MachineKind } from '../lib/machineKind'
import { type LocalFrame, fromLocal, toLocal } from '../lib/projection'
import type { Model, ModelKit } from './models'
import {
  type Fix,
  MAX_DRIVE_MS,
  type Route,
  type Spot,
  easeHeading,
  firstHeading,
  lastDrivenHeading,
  poseAt,
  routeTo,
  turnBetween,
} from './motion'

const MODEL_MIN_PX = 42
const MAX_STEER = 0.6
const COLOUR = { live: 0xc4211c, old: 0x777c80 }

/** A recorded clean point, for driving through. */
export interface PathPoint {
  lon: number
  lat: number
  /** recorded_at, ms */
  timeMs: number
  speed_mps: number | null
  bearing_deg: number | null
}

/** A machine; its own place and time are those of its newest clean point. */
export interface MachineView {
  id: string
  kind: MachineKind
  lon: number
  lat: number
  timeMs: number
  accuracy_m: number | null
  live: boolean
  /** The last hour's clean points in recorded order, ending with the newest. Never empty. */
  path: PathPoint[]
}

/** The times still ahead, to notice a late or newly flagged point. */
const ahead = (fixes: Fix[], t: number) =>
  fixes.filter((f) => f.t > t).map((f) => f.t).join()

export class MachineNode {
  readonly model: Model
  readonly ring: THREE.Mesh<THREE.CircleGeometry, THREE.MeshBasicMaterial>
  private view: MachineView
  private route: Route
  private startedAt: number
  /** When the newest point must have been reached. */
  private deadline: number
  /** What the route was made from. */
  private from: Spot
  private plan = ''
  /** Where the model was last drawn. */
  private at: Spot
  private heading: number
  /** Where it faces once it stands; null: as it stopped. */
  private standing: number | null = null
  private steer = 0
  private driven = 0
  private drawnAt: number

  constructor(
    view: MachineView,
    kit: ModelKit,
    private readonly frame: LocalFrame,
    now: number,
  ) {
    const fixes = this.fixes(view)
    this.model = kit.build(view.kind)
    this.ring = new THREE.Mesh(
      new THREE.CircleGeometry(1, 48),
      new THREE.MeshBasicMaterial({
        transparent: true,
        opacity: 0.18,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    )
    this.ring.frustumCulled = false
    this.view = view
    this.route = routeTo(null, fixes, 0)
    this.at = this.from = this.route.end
    this.startedAt = this.deadline = this.drawnAt = now
    this.heading = firstHeading(fixes)
    this.model.straighten(this.heading)
    this.show(view, now, false)
  }

  get kind(): MachineKind {
    return this.view.kind
  }

  /** `still`: the computer asks for reduced motion. */
  show(view: MachineView, now: number, still: boolean): void {
    const fixes = this.fixes(view)
    const newest = fixes.at(-1)!
    this.view = view
    this.standing = lastDrivenHeading(fixes)
    const stay = still || !view.live
    const newEnd = newest.t !== this.route.end.t
    const onTheWay = this.at.t !== this.route.end.t
    if (newEnd || (onTheWay && (stay || ahead(fixes, this.from.t) !== this.plan))) {
      if (newEnd) this.deadline = now + MAX_DRIVE_MS
      this.from = this.at
      this.plan = ahead(fixes, this.from.t)
      this.route = routeTo(this.at, fixes, stay ? 0 : this.deadline - now)
      this.startedAt = now
      this.driven = 0
      if (this.route.duration === 0) {
        // Placed, not driven: it faces the right way at once, the trolley straight behind.
        this.heading = this.standing ?? this.heading
        this.model.straighten(this.heading)
        this.steer = 0
      }
    }
    const colour = view.live ? COLOUR.live : COLOUR.old
    this.model.paint.color.setHex(colour)
    this.ring.material.color.setHex(colour)
    this.ring.visible = view.accuracy_m !== null
    this.ring.scale.setScalar(view.accuracy_m ?? 1)
    this.ring.position.set(newest.x, newest.y, 0)
  }

  /** Draw the moment `now`. True while there is more to show. */
  step(now: number, metresPerPixel: number): boolean {
    const { group, size } = this.model
    const pose = poseAt(this.route, now - this.startedAt)
    const dt = Math.min(100, Math.max(0, now - this.drawnAt))
    this.drawnAt = now
    this.at = { x: pose.x, y: pose.y, t: pose.t }

    const target = (pose.arrived ? this.standing : null) ?? pose.heading ?? this.heading
    if (pose.driving) {
      const turn = turnBetween(this.heading, target)
      const steer = Math.max(-MAX_STEER, Math.min(MAX_STEER, turn * 2))
      this.steer += (steer - this.steer) * (1 - Math.exp(-dt / 150))
    }
    // While only wandering it keeps facing as it did.
    if (pose.driving || pose.arrived) this.heading = easeHeading(this.heading, target, dt)

    const scale = Math.max(1, (MODEL_MIN_PX * metresPerPixel) / size)
    group.position.set(pose.x, pose.y, 0)
    group.rotation.z = -this.heading
    group.scale.setScalar(scale)
    this.model.animate({
      metres: (pose.driven - this.driven) / scale,
      heading: this.heading,
      steer: this.steer,
      time: now / 1000,
      dt: dt / 1000,
      moving: pose.driving,
    })
    this.driven = pose.driven
    return !pose.arrived || this.heading !== target
  }

  /** Longitude and latitude where the model was last drawn. */
  place(): [number, number] {
    if (this.at.t === this.route.end.t) return [this.view.lon, this.view.lat]
    return fromLocal(this.frame, this.at.x, this.at.y)
  }

  /** Pixels from the machine's place up to just above its drawn roof. */
  labelLift(metresPerPixel: number, pitchDeg: number): number {
    const pitch = (pitchDeg * Math.PI) / 180
    const { group, height } = this.model
    const metres = height * Math.sin(pitch) + Math.cos(pitch) // seen from above: 1 m further
    return 8 + (metres * group.scale.x) / metresPerPixel
  }

  dispose(): void {
    this.model.dispose()
    this.ring.geometry.dispose()
    this.ring.material.dispose()
  }

  private fixes(view: MachineView): Fix[] {
    return view.path.map(({ lon, lat, timeMs, speed_mps, bearing_deg }) => {
      const [x, y] = toLocal(this.frame, lon, lat)
      return { x, y, t: timeMs, speed_mps, bearing_deg }
    })
  }
}
