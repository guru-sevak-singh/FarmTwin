import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Farm, Plan, Section } from '../api/types'
import type { FarmMapProps } from '../map/FarmMap'
import { fakeServer, json, point } from '../test/helpers'
import { App } from './App'

// The map needs WebGL, which tests don't have: keep what it is asked to draw instead.
const drawn = vi.hoisted(() => ({ props: null as unknown }))
vi.mock('../map/FarmMap', () => ({
  FarmMap: (props: unknown) => {
    drawn.props = props
    return null
  },
}))
const map = () => drawn.props as FarmMapProps

const KEY = 'farmtwin-admin-token'
const polygon = { type: 'Polygon' as const, coordinates: [[[76, 30], [76.1, 30], [76, 30.1], [76, 30]]] }
const boundary = (version: number) => ({
  id: `b${version}`,
  version,
  created_at: '2026-12-18T10:00:00Z',
  polygon,
  area: { m2: 26364.5, hectares: 2.63645, acres: 6.514808, killa: 6.514808 },
})
const farm: Farm = { id: 'f', name: 'my farm', timezone: 'Asia/Kolkata', boundary: boundary(2) }
const section = (id: string, more: Partial<Section> = {}): Section => ({
  id,
  name: id,
  crop: 'wheat',
  purpose: 'cash_crop',
  removed_at: null,
  boundary: { polygon },
  area: { m2: 7463.5, hectares: 0.74635, acres: 1.844271, killa: 1.844271 },
  share_of_farm_pct: 28.309,
  current_status: { status: 'sown', happened_at: '2026-12-18T18:30:00Z' },
  ...more,
})
const plan = (id: string, more: Partial<Plan> = {}): Plan => ({
  id,
  farm_boundary_id: 'b2',
  farm_boundary_version: 2,
  agricultural_year: '2026-27',
  season_type: 'rabi',
  name: id,
  start_date: null,
  end_date: null,
  archived: false,
  sections: [section('rectangle'), section('gone', { removed_at: '2026-12-18T10:00:00Z' })],
  ...more,
})

class QuietSocket {
  static opened = 0
  constructor() {
    QuietSocket.opened++
  }
  send() {}
  close() {}
}

function serve(answers: Parameters<typeof fakeServer>[0] = {}, plans: Plan[] = [plan('rabi-test')]) {
  return fakeServer({
    '/api/farm': farm,
    '/api/farm/boundaries': { boundaries: [boundary(2), boundary(1)] },
    '/api/plans': { plans },
    ...Object.fromEntries(plans.map((p) => [`/api/plans/${p.id}`, p])),
    ...answers,
  })
}

const signedIn = () => sessionStorage.setItem(KEY, 'fta_secret')
const refused = () => json({ error: 'invalid_token', message: 'Invalid admin token' }, 401)
const hide = (hidden: boolean) =>
  act(() => {
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(hidden)
    document.dispatchEvent(new Event('visibilitychange'))
  })

beforeEach(() => {
  QuietSocket.opened = 0
  vi.stubGlobal('WebSocket', QuietSocket)
})

describe('signing in', () => {
  async function enter(token: string, remember = false) {
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Admin token'), token)
    if (remember) await user.click(screen.getByLabelText('Remember on this computer'))
    await user.click(screen.getByRole('button', { name: 'Open the farm' }))
  }

  it('opens the farm with a correct token, kept for this tab only', async () => {
    const fake = serve()
    render(<App />)
    expect(fake.paths()).not.toContain('/api/farm')
    await enter('fta_secret')
    await screen.findByRole('heading', { name: 'my farm' })
    expect(sessionStorage.getItem(KEY)).toBe('fta_secret')
    expect(localStorage.getItem(KEY)).toBeNull()
    expect(document.body.innerHTML).not.toContain('fta_secret')
    expect(fake.requests.every((r) => !r.url.href.includes('secret'))).toBe(true)
  })

  it('remembers only when asked', async () => {
    serve()
    render(<App />)
    await enter('fta_secret', true)
    await screen.findByRole('heading', { name: 'my farm' })
    expect(localStorage.getItem(KEY)).toBe('fta_secret')
  })

  it.each(['fta_wrong', 'not ascii ਪੰਜਾਬ'])('refuses %s and keeps nothing', async (token) => {
    serve({ '/api/farm': refused })
    render(<App />)
    await enter(token)
    expect(await screen.findByRole('alert')).toHaveTextContent('not accepted')
    expect(sessionStorage.length + localStorage.length).toBe(0)
  })

  it('accepts the token when there is no farm yet', async () => {
    serve({
      '/api/farm': json({ error: 'farm_not_found', message: 'none' }, 404),
      '/api/farm/boundaries': { boundaries: [] },
    }, [])
    render(<App />)
    await enter('fta_secret')
    expect(await screen.findByText(/No boundary has been recorded/)).toBeVisible()
    expect(screen.getByText(/No plans yet/)).toBeVisible()
  })

  it('waits for a sleeping server instead of blaming the token', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fake = serve({ '/health': 'hang' })
    render(<App />)
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await user.type(screen.getByLabelText('Admin token'), 'fta_secret')
    await user.click(screen.getByRole('button', { name: 'Open the farm' }))
    await act(() => vi.advanceTimersByTimeAsync(4_000))
    expect(screen.getByRole('status')).toHaveTextContent('The server is waking up')
    expect(screen.queryByRole('alert')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(180_000))
    expect(screen.getByRole('status')).toHaveTextContent('The server cannot be reached')
    fake.answers['/health'] = { status: 'ok' }
    await act(() => vi.advanceTimersByTimeAsync(66_000))
    await act(() => vi.advanceTimersByTimeAsync(100)) // signed in; now the farm loads
    expect(screen.getByRole('heading', { name: 'my farm' })).toBeVisible()
    expect(screen.queryByText(/cannot be reached/)).toBeNull()
  })

  it('signs out when the server stops accepting the token', async () => {
    signedIn()
    const fake = serve()
    render(<App />)
    await screen.findByRole('heading', { name: 'my farm' })
    fake.answers['/api/farm'] = refused
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('no longer accepts this token')
    expect(sessionStorage.length).toBe(0)
    expect(screen.queryByText('my farm')).toBeNull()
  })

  it('signs out on request', async () => {
    localStorage.setItem(KEY, 'fta_secret')
    serve()
    render(<App />)
    await screen.findByRole('heading', { name: 'my farm' })
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(screen.getByLabelText('Admin token')).toHaveValue('')
    expect(localStorage.length).toBe(0)
  })
})

describe('a forgotten tab', () => {
  it('sends nothing after 5 minutes hidden, and starts again when shown', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    signedIn()
    const fake = serve()
    render(<App />)
    await act(() => vi.advanceTimersByTimeAsync(1_000))
    hide(true)
    await act(() => vi.advanceTimersByTimeAsync(5 * 60_000 + 100))
    const [requests, sockets] = [fake.requests.length, QuietSocket.opened]
    await act(() => vi.advanceTimersByTimeAsync(3_600_000))
    expect([fake.requests.length, QuietSocket.opened]).toEqual([requests, sockets])
    hide(false)
    await act(() => vi.advanceTimersByTimeAsync(1_000))
    expect(fake.requests.length).toBeGreaterThan(requests)
    expect(QuietSocket.opened).toBe(sockets + 1)
  })
})

describe('farm and sections', () => {
  beforeEach(signedIn)

  it('shows the boundary in every unit, the plan without dates, and no removed section', async () => {
    serve()
    render(<App />)
    expect(await screen.findByText('26,364.5 m²')).toBeVisible()
    for (const unit of ['2.6365 hectares', '6.515 acres', '6.515 killa'])
      expect(screen.getByText(unit)).toBeVisible()
    expect(screen.getByLabelText('Season plan')).toHaveDisplayValue('rabi-test (Rabi 2026-27)')
    expect(map().sections.map((s) => s.id)).toEqual(['rectangle'])
    expect(map().olderBoundary).toBeNull()
  })

  it('shows a section in full, and its history with corrections', async () => {
    const event = (id: string, more: object) => ({
      id,
      status: null,
      retracts: null,
      happened_at: '2026-12-18T18:30:00Z',
      entered_at: '2026-12-19T05:00:00Z',
      note: null,
      retracted: false,
      ...more,
    })
    const fake = serve({
      '/api/sections/rectangle/events': {
        events: [
          event('e1', { status: 'sown', note: 'HD 3086' }),
          event('e2', { status: 'harvested', retracted: true }),
          event('e3', { retracts: 'e2' }),
        ],
      },
    })
    render(<App />)
    await screen.findByText('26,364.5 m²')
    act(() => map().onSection('rectangle')) // a click on the map
    const details = screen.getByRole('region', { name: 'Section details' })
    for (const text of ['wheat', 'Cash crop', 'Sown, 19 Dec 2026, 00:00', '28.309%', '7,463.5 m²'])
      expect(within(details).getByText(text)).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Show status history' }))
    await screen.findByText('Note: HD 3086')
    const rows = within(details).getAllByRole('listitem').map((li) => li.textContent)
    expect(rows.slice(-3)).toEqual([
      'SownHappened 19 Dec 2026, 00:00Entered 19 Dec 2026, 10:30Note: HD 3086',
      'Harvested (retracted)Happened 19 Dec 2026, 00:00Entered 19 Dec 2026, 10:30',
      'Correction: “Harvested” taken backEntered 19 Dec 2026, 10:30',
    ])
    expect(fake.requests.every((r) => (r.init.method ?? 'GET') === 'GET')).toBe(true)
  })

  it('says when a section has no status', async () => {
    serve({}, [plan('p', { sections: [section('new', { current_status: null })] })])
    render(<App />)
    expect(await screen.findByRole('button', { name: /new wheat · No status/ })).toBeVisible()
  })

  it('offers archived plans only when asked, and draws an older boundary', async () => {
    const old = plan('old', { archived: true, farm_boundary_id: 'b1', farm_boundary_version: 1 })
    serve({}, [plan('now'), old])
    render(<App />)
    const list = await screen.findByLabelText('Season plan')
    expect(within(list).getAllByRole('option')).toHaveLength(1)
    await userEvent.click(screen.getByLabelText('Show archived plans'))
    await userEvent.selectOptions(list, 'old')
    expect(await screen.findByText(/older boundary version 1/)).toBeVisible()
    expect(map().olderBoundary).not.toBeNull()
  })

  it('updates on refresh, and keeps the earlier data when a refresh fails', async () => {
    const fake = serve()
    render(<App />)
    await screen.findByRole('button', { name: /rectangle wheat · Sown/ })
    const growing = { status: 'growing', happened_at: '2026-12-19T00:00:00Z' }
    fake.answers['/api/plans/rabi-test'] = plan('rabi-test', {
      sections: [section('rectangle', { current_status: growing })],
    })
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    await screen.findByRole('button', { name: /rectangle wheat · Growing/ })
    const asOf = screen.getByText(/^As of/).textContent
    fake.answers['/api/plans'] = json({ error: 'broken', message: 'Broken.' }, 400)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('showing the earlier data. Broken.')
    expect(screen.getByText(/^As of/).textContent).toContain(asOf!.slice(0, 25))
    expect(screen.getByRole('button', { name: /rectangle wheat · Growing/ })).toBeVisible()
  })
})

describe('machines and tracks', () => {
  const NOW = Date.parse('2026-12-19T10:10:00Z')
  const socket: { current: { onmessage?: (e: { data: string }) => void } | null } = { current: null }
  const send = (body: unknown) =>
    act(async () => {
      socket.current!.onmessage!({ data: JSON.stringify(body) })
      await vi.advanceTimersByTimeAsync(10)
    })

  const devices = [
    { id: 'd1', name: 'Moto', status: 'active', current_machine_id: 'm1', last_recorded_at: '2026-12-19T10:09:50Z' },
    { id: 'd2', name: 'Spare', status: 'active', current_machine_id: null, last_recorded_at: null },
  ]
  const track = [
    point('a', '2026-12-19T06:00:00Z', { segment_start: true }),
    point('b', '2026-12-19T06:01:00Z'),
    point('c', '2026-12-19T07:00:00Z', { segment_start: true }),
  ]
  const bad = point('x', '2026-12-19T06:00:30Z', { flags: ['low_accuracy'], accuracy_m: null })

  async function open(more = {}) {
    vi.useFakeTimers({ now: NOW, shouldAdvanceTime: true })
    signedIn()
    vi.stubGlobal(
      'WebSocket',
      class {
        onmessage?: (e: { data: string }) => void
        constructor() {
          socket.current = this
        }
        send() {}
        close() {}
      },
    )
    const fake = serve({
      '/api/devices': { devices },
      '/api/machines': { machines: [{ id: 'm1', name: 'Tractor' }] },
      '/api/latest': { latest: [point('now', '2026-12-19T10:09:50Z')] },
      '/api/history/points': (url: URL) => ({
        points: url.searchParams.get('clean') === 'true' ? track : [track[0], bad, track[1], track[2]],
        next_cursor: null,
      }),
      ...more,
    })
    render(<App />)
    await act(() => vi.advanceTimersByTimeAsync(50))
    await send({ type: 'ready' })
    return { fake, user: userEvent.setup({ advanceTimers: vi.advanceTimersByTime }) }
  }

  it('labels markers, lists devices without a position, and goes inactive after 2 minutes', async () => {
    const { user } = await open()
    expect(map().machines).toMatchObject([{ label: 'Tractor', live: true, note: '15:39:50' }])
    await user.click(screen.getByRole('tab', { name: 'Live' }))
    expect(screen.getByText(/No position yet/).closest('li')).toHaveTextContent('Spare')
    expect(screen.getByText(/are drawings/)).toHaveTextContent('cannot tell whether a tool is switched on')
    await act(() => vi.advanceTimersByTimeAsync(2 * 60_000))
    expect(map().machines).toMatchObject([{ live: false, note: 'last seen 2 min ago', lat: 30.7 }])
    expect(screen.getByText('Not live')).toBeVisible()
  })

  it('hands the map the model for the machine type and the points to drive through', async () => {
    await open({ '/api/machines': { machines: [{ id: 'm1', name: 'Swaraj', type: 'Seed Drill' }] } })
    await send({
      type: 'points',
      points: [
        point('b', '2026-12-19T10:09:59Z', { lat: 30.8 }),
        point('a', '2026-12-19T10:09:58Z', { lat: 30.75 }),
        point('bad', '2026-12-19T10:09:57Z', { lat: 40, flags: ['impossible_jump'] }),
      ],
    })
    const [m] = map().machines
    expect(m).toMatchObject({ label: 'Swaraj', kind: 'seed drill' })
    expect(m!.path.slice(-2).map((p) => p.lat)).toEqual([30.75, 30.8])
    expect(m!.path.every((p) => p.lat < 31)).toBe(true)
  })

  it('moves the marker on a live message', async () => {
    await open()
    await send({ type: 'points', points: [point('next', '2026-12-19T10:09:59Z', { lat: 30.8 })] })
    expect(map().machines).toMatchObject([{ lat: 30.8, live: true }])
  })

  it('asks for today in the farm zone, shows gaps, and switches between clean and raw', async () => {
    const { fake, user } = await open()
    await user.click(screen.getByRole('tab', { name: 'Past track' }))
    await user.click(screen.getByRole('button', { name: 'Show track' }))
    const result = screen.getByRole('region', { name: 'Track' })
    await waitFor(() => expect(result).toHaveTextContent('3 points in 2 lines'))
    const url = fake.requests.at(-1)!.url.searchParams
    expect([url.get('machine_id'), url.get('from'), url.get('to')]).toEqual([
      'm1',
      '2026-12-18T18:30:00Z',
      '2026-12-19T18:30:00Z',
    ])
    expect(map().track!.lines.map((l) => l.length)).toEqual([2, 1])
    await user.click(screen.getByLabelText(/Show every raw point/))
    await waitFor(() => expect(result).toHaveTextContent('4 points in 2 lines, 1 flagged'))
    expect(map().track!.flagged).toHaveLength(1)
  })

  it('refuses a long range without asking the server, and reports an empty one', async () => {
    const { fake, user } = await open({ '/api/history/points': { points: [], next_cursor: null } })
    await user.click(screen.getByRole('tab', { name: 'Past track' }))
    const before = fake.requests.length
    const from = screen.getByLabelText('From')
    await user.clear(from)
    await user.type(from, '2026-11-01T00:00')
    await user.click(screen.getByRole('button', { name: 'Show track' }))
    expect(screen.getByRole('alert')).toHaveTextContent('at most 31 days')
    expect(fake.requests.length).toBe(before)
    await user.clear(from)
    await user.type(from, '2026-12-01T00:00')
    await user.click(screen.getByRole('button', { name: 'Show track' }))
    expect(await screen.findByText('No points in this period.')).toBeVisible()
  })

  it('marks a track incomplete when a page fails', async () => {
    const { user } = await open({
      '/api/history/points': (url: URL) =>
        url.searchParams.has('cursor')
          ? new TypeError('gone')
          : { points: track, next_cursor: url.searchParams.has('machine_id') ? 'more' : null },
    })
    await user.click(screen.getByRole('tab', { name: 'Past track' }))
    await user.click(screen.getByRole('button', { name: 'Show track' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Not complete: only the first 3 points are shown',
    )
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible()
  })

  it('shows a point with its section, and unknown values as unknown', async () => {
    const { user } = await open({
      '/api/locate': {
        in_farm: true,
        sections: [{ plan_id: 'p', plan_name: 'rabi-test', section_id: 's', section_name: 'rectangle' }],
      },
    })
    await user.click(screen.getByRole('tab', { name: 'Past track' }))
    await user.click(screen.getByRole('button', { name: 'Show track' }))
    await screen.findByText(/3 points in/)
    await user.click(screen.getByLabelText(/Show every raw point/))
    await screen.findByText(/4 points in/)
    act(() => map().onTrackPoint('x'))
    const details = await screen.findByRole('region', { name: 'Point details' })
    await within(details).findByText('rectangle (plan rabi-test)')
    expect(details).toHaveTextContent('Time19 Dec 2026, 11:30:30 (Asia/Kolkata)')
    expect(details).toHaveTextContent('AccuracyUnknownSpeedUnknownFlagsLow accuracy')
  })
})
