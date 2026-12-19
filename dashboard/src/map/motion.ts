/**
 * How a machine drives through its recorded points (design D3, D4 of
 * dashboard-machine-models). Pure: no three.js, no browser, no clock of its own.
 *
 * Places are metres from the farm's origin (x east, y north), headings are radians
 * clockwise from north, times are milliseconds.
 */
import { LIVE_GAP_MS } from '../config'

/** Below this a phone's movement and bearing are only GPS wander. */
export const DRIVING_MPS = 0.5
/** The model is never longer than this behind the newest point. */
export const MAX_DRIVE_MS = 10_000
const MIN_STEP_M = 0.05 // a shorter step has no usable direction

/** A place on the recorded track, and the recorded time that belongs to it. */
export interface Spot {
  x: number
  y: number
  t: number
}

export interface Fix extends Spot {
  speed_mps: number | null
  bearing_deg: number | null
}

interface Leg {
  from: Spot
  to: Spot
  /** When it is drawn, from the start of the route. */
  start: number
  end: number
  length: number
  driving: boolean
  heading: number | null
}

export interface Route {
  legs: Leg[]
  duration: number
  end: Spot
}

export interface Pose extends Spot {
  /** Really moving, so wheels and tools may turn. */
  driving: boolean
  /** Where it is going; null: keep facing as before. */
  heading: number | null
  /** Metres driven since the start of the route, without GPS wander. */
  driven: number
  arrived: boolean
}

/**
 * The way from where the model is drawn to the newest of `fixes` (clean, in recorded order,
 * at least one), through every fix between, at the recorded pace or faster to fit `maxMs`.
 */
export function routeTo(at: Spot | null, fixes: Fix[], maxMs: number): Route {
  const newest = fixes.at(-1)!
  const end = { x: newest.x, y: newest.y, t: newest.t }
  if (!at || maxMs <= 0) return { legs: [], duration: 0, end }

  let legs: Leg[] = []
  let from: Spot = at
  for (const to of fixes) {
    if (to.t <= at.t) continue
    if (to.t - from.t > LIVE_GAP_MS) {
      legs = [] // nobody knows the way across a gap: go on from its far side
    } else {
      const length = Math.hypot(to.x - from.x, to.y - from.y)
      const speed = to.speed_mps ?? length / ((to.t - from.t) / 1000)
      const driving = speed >= DRIVING_MPS
      const heading =
        driving && length >= MIN_STEP_M ? Math.atan2(to.x - from.x, to.y - from.y) : null
      legs.push({ from, to, start: 0, end: 0, length, driving, heading })
    }
    from = to
  }
  const first = legs[0]
  if (!first) return { legs, duration: 0, end }
  const pace = Math.min(1, maxMs / (end.t - first.from.t))
  for (const leg of legs) {
    leg.start = (leg.from.t - first.from.t) * pace
    leg.end = (leg.to.t - first.from.t) * pace
  }
  return { legs, duration: legs.at(-1)!.end, end }
}

export function poseAt(route: Route, elapsed: number): Pose {
  let driven = 0
  let heading: number | null = null
  for (const leg of route.legs) {
    heading = leg.heading ?? heading
    if (elapsed < leg.end) {
      const k = Math.max(0, (elapsed - leg.start) / (leg.end - leg.start))
      const { from, to, driving } = leg
      return {
        x: from.x + (to.x - from.x) * k,
        y: from.y + (to.y - from.y) * k,
        t: from.t + (to.t - from.t) * k,
        driving,
        heading,
        driven: driven + (driving ? leg.length * k : 0),
        arrived: false,
      }
    }
    if (leg.driving) driven += leg.length
  }
  return { ...route.end, driving: false, heading, driven, arrived: true }
}

const radians = (degrees: number) => (degrees * Math.PI) / 180

/** Where a standing machine faces: the last bearing it had while really moving. */
export function lastDrivenHeading(fixes: Fix[]): number | null {
  const fix = fixes.findLast((f) => f.bearing_deg !== null && (f.speed_mps ?? 0) >= DRIVING_MPS)
  return fix ? radians(fix.bearing_deg!) : null
}

/** The same for a machine that has not been drawn before. */
export function firstHeading(fixes: Fix[]): number {
  return lastDrivenHeading(fixes) ?? radians(fixes.at(-1)?.bearing_deg ?? 0)
}

/** From one heading to another the short way round, -π to π. */
export function turnBetween(from: number, to: number): number {
  return Math.atan2(Math.sin(to - from), Math.cos(to - from))
}

/** Move `from` towards `to`, nearly all the way in half a second; ends exactly on it. */
export function easeHeading(from: number, to: number, dtMs: number): number {
  const turn = turnBetween(from, to)
  return Math.abs(turn) < 0.005 ? to : to - turn * Math.exp(-dtMs / 150)
}

/**
 * The heading of something pulled on a hitch `length` behind, after the hitch moved
 * `distance` metres in direction `pull`.
 */
export function followHitch(heading: number, pull: number, distance: number, length: number): number {
  const angle = turnBetween(pull, heading)
  return pull + 2 * Math.atan(Math.tan(angle / 2) * Math.exp(-distance / length))
}
