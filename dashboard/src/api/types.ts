/** Shapes of the backend's answers, as documented in backend/README.md. */
import type { Polygon } from 'geojson'

/** m2, hectares, acres, killa and, when configured, bigha. */
export type Area = Record<string, number>

export interface FarmBoundary {
  id: string
  version: number
  created_at: string
  polygon: Polygon
  area: Area
}

export interface Farm {
  id: string
  name: string
  timezone: string
  boundary: FarmBoundary | null
}

export interface PlanSummary {
  id: string
  farm_boundary_id: string
  farm_boundary_version: number
  agricultural_year: string
  season_type: string
  name: string
  start_date: string | null
  end_date: string | null
  archived: boolean
}

export interface Section {
  id: string
  name: string | null
  crop: string
  purpose: string
  removed_at: string | null
  boundary: { polygon: Polygon }
  area: Area
  share_of_farm_pct: number
  current_status: { status: string; happened_at: string } | null
}

export interface Plan extends PlanSummary {
  sections: Section[]
}

export interface Device {
  id: string
  name: string
  status: string
  current_machine_id: string | null
  last_recorded_at: string | null
}

export interface Machine {
  id: string
  name: string
  /** Free text, such as "tractor" or "mower". */
  type: string
}

export interface Point {
  id: string
  device_id: string
  machine_id: string | null
  recorded_at: string
  lat: number
  lon: number
  accuracy_m: number | null
  speed_mps: number | null
  bearing_deg: number | null
  flags: string[]
}

export interface TrackPoint extends Point {
  segment_start: boolean
}

export type LiveMessage =
  | { type: 'ready' }
  | { type: 'ping' }
  | { type: 'points'; points: Point[] }
  | { type: 'flags_changed'; points: { id: string; flags: string[] }[] }

export interface SectionEvent {
  id: string
  kind: string
  status: string | null
  retracts: string | null
  happened_at: string
  entered_at: string
  note: string | null
  retracted: boolean
}

export interface Located {
  in_farm: boolean
  sections: { plan_id: string; plan_name: string; section_id: string; section_name: string | null }[]
}
