/**
 * The one coordinate path from GPS to the 3D scene (design D5).
 *
 * Graphics cards use 32-bit numbers, too coarse for world coordinates. So every point is
 * projected to Web Mercator in 64-bit, the origin is subtracted, and only the small
 * difference is handed on, in metres at the origin: x east, y north. Each point is
 * projected on its own, so the result matches MapLibre's own drawing exactly.
 */
const EARTH_CIRCUMFERENCE_M = 2 * Math.PI * 6371008.8 // the radius MapLibre uses

export interface Mercator {
  x: number
  y: number
}

/** Web Mercator in MapLibre's units: 0..1 across the world, y pointing south. */
export function mercator(lon: number, lat: number): Mercator {
  return {
    x: (180 + lon) / 360,
    y: (180 - (180 / Math.PI) * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))) / 360,
  }
}

export interface LocalFrame {
  origin: Mercator
  /** Mercator units per metre at the origin. */
  unitsPerMetre: number
}

export function localFrame(lon: number, lat: number): LocalFrame {
  return {
    origin: mercator(lon, lat),
    unitsPerMetre: 1 / (EARTH_CIRCUMFERENCE_M * Math.cos((lat * Math.PI) / 180)),
  }
}

/** The way back, for placing labels. */
export function fromLocal(frame: LocalFrame, x: number, y: number): [number, number] {
  const mx = frame.origin.x + x * frame.unitsPerMetre
  const my = frame.origin.y - y * frame.unitsPerMetre
  const lat = (Math.atan(Math.exp(((180 - my * 360) * Math.PI) / 180)) * 360) / Math.PI - 90
  return [mx * 360 - 180, lat]
}

export function toLocal(frame: LocalFrame, lon: number, lat: number): [number, number] {
  const m = mercator(lon, lat)
  return [
    (m.x - frame.origin.x) / frame.unitsPerMetre,
    (frame.origin.y - m.y) / frame.unitsPerMetre,
  ]
}
