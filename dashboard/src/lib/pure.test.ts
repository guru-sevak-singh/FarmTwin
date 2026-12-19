import { MercatorCoordinate } from 'maplibre-gl'
import { describe, expect, it } from 'vitest'
import type { PlanSummary } from '../api/types'
import { point } from '../test/helpers'
import { areaLines, firstChoice, statusOf } from './plans'
import { LivePoints } from './points'
import { localFrame, mercator, toLocal } from './projection'
import { checkRange, epochMicros, formatAge, formatTime, todayRange, zonedToUtc } from './time'

const ZONE = 'Asia/Kolkata'

describe('projection', () => {
  it('matches 64-bit Mercator within 1 cm after conversion to 32-bit, up to 5 km away', () => {
    const [lon0, lat0] = [76.7331482, 30.7333148]
    const frame = localFrame(lon0, lat0)
    let worst = 0
    for (let i = 0; i < 2000; i++) {
      const lat = lat0 + (Math.sin(i * 12.9) * 5000) / 111_000
      const lon = lon0 + (Math.cos(i * 78.2) * 5000) / 95_000
      const [x, y] = toLocal(frame, lon, lat).map(Math.fround) as [number, number]
      const exact = mercator(lon, lat)
      const dx = x * frame.unitsPerMetre + frame.origin.x - exact.x
      const dy = frame.origin.y - y * frame.unitsPerMetre - exact.y
      worst = Math.max(worst, Math.hypot(dx, dy) / frame.unitsPerMetre)
    }
    expect(worst).toBeLessThan(0.01)
  })

  it('is the same projection and scale as the map itself', () => {
    const [lon, lat] = [76.7331482, 30.7333148]
    const theirs = MercatorCoordinate.fromLngLat([lon, lat])
    const frame = localFrame(lon, lat)
    const scale = theirs.meterInMercatorCoordinateUnits()
    expect(Math.abs(frame.origin.x - theirs.x) / scale).toBeLessThan(1e-6)
    expect(Math.abs(frame.origin.y - theirs.y) / scale).toBeLessThan(1e-6)
    expect(frame.unitsPerMetre / scale).toBeCloseTo(1, 12)
  })

  it('measures metres near the origin, east and north positive', () => {
    const frame = localFrame(76.7, 30.7)
    const [x, y] = toLocal(frame, 76.701, 30.701)
    expect(x).toBeCloseTo(95.6, 0)
    expect(y).toBeCloseTo(111.2, 0)
  })
})

describe('time', () => {
  it('reads a day in India whatever the computer zone is', () => {
    expect(checkRange('2026-12-19T00:00', '2026-12-20T00:00', ZONE)).toEqual({
      ok: true,
      from: '2026-12-18T18:30:00Z',
      to: '2026-12-19T18:30:00Z',
    })
    expect(zonedToUtc('2026-07-01T12:00', 'Europe/London')).toBe('2026-07-01T11:00:00Z')
  })

  it('refuses ranges the server would refuse', () => {
    expect(checkRange('2026-11-01T00:00', '2026-12-11T00:00', ZONE)).toMatchObject({ ok: false })
    expect(checkRange('2026-11-01T00:00', '2026-12-02T00:00', ZONE)).toMatchObject({ ok: true })
    expect(checkRange('2026-12-02T00:00', '2026-12-02T00:00', ZONE)).toMatchObject({ ok: false })
    expect(checkRange('', '2026-12-02T00:00', ZONE)).toMatchObject({ ok: false })
  })

  it('finds today in the farm zone', () => {
    expect(todayRange(ZONE, Date.parse('2026-10-31T19:00:00Z'))).toEqual({
      from: '2026-11-01T00:00',
      to: '2026-11-02T00:00',
    })
  })

  it('keeps microseconds when ordering', () => {
    expect(epochMicros('2026-12-19T10:00:00.000002Z') - epochMicros('2026-12-19T10:00:00Z')).toBe(2)
    expect(epochMicros('2026-12-19T10:00:00.5Z') - epochMicros('2026-12-19T10:00:00Z')).toBe(500_000)
  })

  it('shows farm time and ages', () => {
    expect(formatTime('2026-12-18T18:30:00Z', ZONE)).toBe('19 Dec 2026, 00:00:00')
    expect(formatAge(125_000)).toBe('2 min ago')
    expect(formatAge(86_400_000)).toBe('1 day ago')
  })
})

describe('plans', () => {
  const plan = (name: string, more: Partial<PlanSummary> = {}): PlanSummary => ({
    id: name,
    farm_boundary_id: 'b1',
    farm_boundary_version: 1,
    agricultural_year: '2026-27',
    season_type: 'rabi',
    name,
    start_date: null,
    end_date: null,
    archived: false,
    ...more,
  })
  const late = Date.parse('2026-10-31T19:00:00Z') // already 1 November in India

  it('chooses the newest plan running today, in the farm zone', () => {
    const running = plan('running', { start_date: '2026-11-01' })
    const plans = [plan('newest'), running, plan('older', { start_date: '2026-01-01' })]
    expect(firstChoice(plans, ZONE, late)?.name).toBe('running')
    expect(firstChoice(plans, 'UTC', late)?.name).toBe('older')
  })

  it('counts the end date as running, and the day after as not', () => {
    const plans = [plan('newest'), plan('old', { start_date: '2026-10-01', end_date: '2026-11-01' })]
    expect(firstChoice(plans, ZONE, late)?.name).toBe('old')
    expect(firstChoice(plans, ZONE, late + 86_400_000)?.name).toBe('newest')
  })

  it('falls back to the newest, never to an archived one', () => {
    expect(firstChoice([plan('rabi-test')], ZONE, late)?.name).toBe('rabi-test')
    const gone = plan('gone', { archived: true, start_date: '2026-01-01' })
    expect(firstChoice([gone, plan('kept')], ZONE, late)?.name).toBe('kept')
    expect(firstChoice([gone], ZONE, late)).toBeNull()
  })

  it('shows every unit the server gives, and unknown statuses in words', () => {
    expect(areaLines({ m2: 26364.5, hectares: 2.63645, acres: 6.514808, killa: 6.514808 })).toEqual(
      ['26,364.5 m²', '2.6365 hectares', '6.515 acres', '6.515 killa'],
    )
    expect(statusOf('some_new_one').label).toBe('Some new one')
    expect(statusOf(null).label).toBe('No status')
  })
})

describe('live points', () => {
  const NOW = Date.parse('2026-12-19T10:10:00Z')
  const at = (hhmm: string) => `2026-12-19T${hhmm}:00Z`
  const ids = (lines: { id: string }[][]) => lines.map((l) => l.map((p) => p.id))

  it('does not go back for a backlog, and drops what is too old to show', () => {
    const p = new LivePoints()
    p.add([point('now', at('10:09'))], NOW)
    p.add([point('old', '2026-12-18T09:00:00Z')], NOW)
    expect(p.marker('d1')?.id).toBe('now')
    expect(ids(p.trail('d1', NOW))).toEqual([['now']])
  })

  it('keeps an old position as the marker when there is nothing newer', () => {
    const p = new LivePoints()
    p.add([point('old', '2026-12-10T09:00:00Z')], NOW)
    expect(p.marker('d1')?.id).toBe('old')
    expect(p.trail('d1', NOW)).toEqual([])
  })

  it('puts late points in order and breaks at gaps over 120 s', () => {
    const p = new LivePoints()
    p.add([point('a', at('10:00')), point('c', at('10:02')), point('z', at('10:09'))], NOW)
    p.add([point('b', at('10:01'))], NOW)
    expect(ids(p.trail('d1', NOW))).toEqual([['a', 'b', 'c'], ['z']])
  })

  it('never moves to a flagged point', () => {
    const p = new LivePoints()
    p.add([point('a', at('10:08')), point('b', at('10:09'), { flags: ['impossible_jump'] })], NOW)
    expect(p.marker('d1')?.id).toBe('a')
  })

  it('applies changed flags, and says when the server must be asked', () => {
    const p = new LivePoints()
    p.add([point('a', at('10:08')), point('b', at('10:09'))], NOW)
    expect(p.setFlags([{ id: 'b', flags: ['impossible_jump'] }])).toBe(true)
    expect(p.marker('d1')?.id).toBe('a')
    expect(p.setFlags([{ id: 'b', flags: [] }])).toBe(false)
    expect(p.marker('d1')?.id).toBe('b')
    expect(p.setFlags([{ id: 'unknown', flags: ['low_accuracy'] }])).toBe(false)
    expect(p.setFlags([{ id: 'unknown', flags: [] }])).toBe(true)
  })

  it('gives the same result for any arrival order', () => {
    const points = Array.from({ length: 40 }, (_, i) =>
      point(`p${i}`, new Date(NOW - i * 47_000).toISOString(), {
        flags: i % 7 === 0 ? ['low_accuracy'] : [],
        device_id: i % 2 ? 'd1' : 'd2',
      }),
    )
    const result = (list: typeof points) => {
      const p = new LivePoints()
      for (const one of list) p.add([one], NOW)
      return ['d1', 'd2'].map((d) => [p.marker(d)?.id, ids(p.trail(d, NOW))])
    }
    const expected = result(points)
    expect(result([...points].reverse())).toEqual(expected)
    for (let k = 3; k < 12; k += 2)
      expect(result([...points].sort((a, b) => ((a.lat + parseInt(a.id.slice(1)) * k) % 13) - ((b.lat + parseInt(b.id.slice(1)) * k) % 13)))).toEqual(expected)
  })
})
