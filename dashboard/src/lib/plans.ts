import type { Area, PlanSummary } from '../api/types'
import { today } from './time'

/** Same rule as the server's point lookup: a plan without a start date is never running. */
export function isRunning(plan: PlanSummary, day: string): boolean {
  return (
    !plan.archived &&
    plan.start_date !== null &&
    plan.start_date <= day &&
    (plan.end_date === null || day <= plan.end_date)
  )
}

/** The newest running plan, else the newest. `plans` is newest first, as the server sends it. */
export function firstChoice(plans: PlanSummary[], zone: string, nowMs: number): PlanSummary | null {
  const day = today(zone, nowMs).toString()
  const current = plans.filter((p) => !p.archived)
  return current.find((p) => isRunning(p, day)) ?? current[0] ?? null
}

export const STATUS: Record<string, { label: string; colour: string }> = {
  planned: { label: 'Planned', colour: '#7a8fb8' },
  land_preparation: { label: 'Land preparation', colour: '#8a5a3c' },
  sown: { label: 'Sown', colour: '#d9a514' },
  growing: { label: 'Growing', colour: '#2f9e44' },
  harvesting: { label: 'Harvesting', colour: '#e8590c' },
  harvested: { label: 'Harvested', colour: '#8e44ad' },
  fallow: { label: 'Fallow', colour: '#5c6670' },
}
export const NO_STATUS = { label: 'No status', colour: '#ffffff' }

export function statusOf(status: string | null | undefined): { label: string; colour: string } {
  if (!status) return NO_STATUS
  return STATUS[status] ?? { label: words(status), colour: NO_STATUS.colour }
}

export function words(code: string): string {
  const s = code.replaceAll('_', ' ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

const UNITS: Record<string, [label: string, digits: number]> = {
  m2: ['m²', 1],
  hectares: ['hectares', 4],
  acres: ['acres', 3],
  killa: ['killa', 3],
  bigha: ['bigha', 3],
}

/** Every unit the server gives, in its order. */
export function areaLines(area: Area): string[] {
  return Object.entries(area).map(([unit, value]) => {
    const [label, digits] = UNITS[unit] ?? [words(unit), 3]
    return `${value.toLocaleString('en-IN', { maximumFractionDigits: digits })} ${label}`
  })
}
