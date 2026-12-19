/**
 * The live view's points (design D6): pure data, no browser.
 *
 * Holds the last hour of points of each device, plus its newest clean one however old. What
 * is shown depends only on the points held, never on the order they arrived in.
 */
import type { Point } from '../api/types'
import { LIVE_GAP_MS, TRAIL_MS } from '../config'
import { epochMicros } from './time'

export interface Timed extends Point {
  /** recorded_at in microseconds. */
  t: number
}

const order = (a: Timed, b: Timed) => a.t - b.t || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
const isClean = (p: Point) => p.flags.length === 0

export class LivePoints {
  private byId = new Map<string, Timed>()

  /** Add points or replace ones already held (by ID), then drop what is too old to show. */
  add(points: Point[], nowMs: number): void {
    for (const p of points) this.byId.set(p.id, { ...p, t: epochMicros(p.recorded_at) })
    this.prune(nowMs)
  }

  /**
   * Apply changed flags. True when the server must be asked again: a marker lost its point,
   * or a point not held here became clean (its position isn't in the message).
   */
  setFlags(changes: { id: string; flags: string[] }[]): boolean {
    const markers = new Set(this.devices().map((d) => this.marker(d)?.id))
    let ask = false
    for (const { id, flags } of changes) {
      const p = this.byId.get(id)
      if (p) this.byId.set(id, { ...p, flags })
      if (p ? flags.length > 0 && markers.has(id) : flags.length === 0) ask = true
    }
    return ask
  }

  devices(): string[] {
    return [...new Set([...this.byId.values()].map((p) => p.device_id))].sort()
  }

  /** The newest clean point: where the machine is, or was last seen. */
  marker(deviceId: string): Timed | null {
    return this.clean(deviceId).at(-1) ?? null
  }

  /** The last hour's clean points as separate lines, broken at gaps. */
  trail(deviceId: string, nowMs: number): Timed[][] {
    const lines: Timed[][] = []
    let previous: Timed | undefined
    for (const p of this.clean(deviceId)) {
      if (p.t < (nowMs - TRAIL_MS) * 1000) continue
      if (previous && p.t - previous.t <= LIVE_GAP_MS * 1000) lines.at(-1)!.push(p)
      else lines.push([p])
      previous = p
    }
    return lines
  }

  private clean(deviceId: string): Timed[] {
    return [...this.byId.values()]
      .filter((p) => p.device_id === deviceId && isClean(p))
      .sort(order)
  }

  private prune(nowMs: number): void {
    const keep = new Set(this.devices().map((d) => this.marker(d)?.id))
    for (const p of this.byId.values())
      if (p.t < (nowMs - TRAIL_MS) * 1000 && !keep.has(p.id)) this.byId.delete(p.id)
  }
}
