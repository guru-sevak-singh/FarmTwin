/** Times: kept in UTC, picked and shown in the farm's time zone, never the computer's (D9). */
import { Temporal } from 'temporal-polyfill'

export const DEFAULT_ZONE = 'Asia/Kolkata'

/** Microseconds since 1970: the server's full precision, and still an exact number. */
export function epochMicros(iso: string): number {
  const fraction = /\.(\d+)/.exec(iso)?.[1] ?? ''
  const whole = Date.parse(iso.replace(/\.\d+/, ''))
  return whole * 1000 + Number(fraction.padEnd(6, '0').slice(0, 6))
}

/** A `datetime-local` value read as wall time in `zone`, as a UTC ISO string. */
export function zonedToUtc(local: string, zone: string): string {
  return Temporal.PlainDateTime.from(local).toZonedDateTime(zone).toInstant().toString()
}

export function today(zone: string, nowMs: number): Temporal.PlainDate {
  return Temporal.Instant.fromEpochMilliseconds(nowMs).toZonedDateTimeISO(zone).toPlainDate()
}

/** Today from midnight to midnight, as `datetime-local` values. */
export function todayRange(zone: string, nowMs: number): { from: string; to: string } {
  const day = today(zone, nowMs)
  return { from: `${day}T00:00`, to: `${day.add({ days: 1 })}T00:00` }
}

export function formatTime(iso: string, zone: string, seconds = true): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: zone,
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    ...(seconds ? { second: '2-digit' } : {}),
    hourCycle: 'h23',
  }).format(new Date(iso))
}

export function formatAge(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  if (s < 60) return `${s} s ago`
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  const days = Math.floor(s / 86400)
  return days === 1 ? '1 day ago' : `${days} days ago`
}

export type RangeCheck = { ok: true; from: string; to: string } | { ok: false; reason: string }

/** The server's rules, checked before anything is sent. */
export function checkRange(from: string, to: string, zone: string): RangeCheck {
  let a: string, b: string
  try {
    a = zonedToUtc(from, zone)
    b = zonedToUtc(to, zone)
  } catch {
    return { ok: false, reason: 'Choose a start and an end.' }
  }
  const length = Date.parse(b) - Date.parse(a)
  if (length <= 0) return { ok: false, reason: 'The end must be after the start.' }
  if (length > 31 * 86_400_000) return { ok: false, reason: 'The range can be at most 31 days.' }
  return { ok: true, from: a, to: b }
}
