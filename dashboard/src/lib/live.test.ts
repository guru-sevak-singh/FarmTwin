import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Point } from '../api/types'
import { client, fakeServer, json, point } from '../test/helpers'
import { LiveFeed } from './live'

const NOW = Date.parse('2026-12-19T10:10:00Z')
const ago = (seconds: number) => new Date(NOW - seconds * 1000).toISOString()

class FakeSocket {
  static all: FakeSocket[] = []
  sent: string[] = []
  closed = false
  onopen?: () => void
  onclose?: (e: { code: number }) => void
  onmessage?: (e: { data: string }) => void
  constructor(readonly url: string) {
    FakeSocket.all.push(this)
  }
  send(text: string) {
    this.sent.push(text)
  }
  close() {
    this.closed = true
  }
  message(body: unknown) {
    this.onmessage?.({ data: JSON.stringify(body) })
  }
  ready() {
    this.onopen?.()
    this.message({ type: 'ready' })
  }
}

const last = () => FakeSocket.all.at(-1)!
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers({ now: NOW })
  FakeSocket.all = []
  vi.stubGlobal('WebSocket', FakeSocket)
})

function setup(track: Point[], more = {}) {
  const fake = fakeServer({
    '/api/devices': {
      devices: [{ id: 'd1', name: 'Moto', status: 'active', current_machine_id: null, last_recorded_at: ago(5) }],
    },
    '/api/machines': { machines: [] },
    '/api/latest': () => ({ latest: track.slice(-1) }),
    '/api/history/points': () => ({ points: track, next_cursor: null }),
    ...more,
  })
  const refused = vi.fn()
  const { api, server } = client(refused)
  const feed = new LiveFeed('wss://api.test/api/live', api, server)
  feed.start()
  const trail = () => feed.state.get().points.trail('d1', NOW).flat().map((p) => p.id)
  const marker = () => feed.state.get().points.marker('d1')?.id
  return { fake, feed, refused, trail, marker, track }
}

describe('live feed', () => {
  it('sends the token only as the first message, then loads the last hour', async () => {
    const { feed, trail, fake } = setup([point('a', ago(20)), point('b', ago(10))])
    await tick()
    last().ready()
    await tick()
    expect(last().url).toBe('wss://api.test/api/live')
    expect(last().sent).toEqual(['{"type":"auth","token":"fta_secret"}'])
    expect(feed.state.get()).toMatchObject({ connected: true, loaded: true })
    expect(trail()).toEqual(['a', 'b'])
    expect(fake.requests.every((r) => !r.url.href.includes('secret'))).toBe(true)
  })

  it('shows a point once when it arrives both ways, and loses none that arrive meanwhile', async () => {
    let answer!: (v: unknown) => void
    const { trail, marker } = setup([point('a', ago(20)), point('b', ago(10))], {
      '/api/latest': () => new Promise((r) => (answer = r)).then(() => json({ latest: [] })),
    })
    await tick()
    last().ready()
    await tick()
    last().message({ type: 'points', points: [point('b', ago(10)), point('c', ago(5))] })
    last().message({ type: 'flags_changed', points: [{ id: 'a', flags: ['impossible_jump'] }] })
    answer(null)
    await tick()
    expect(trail()).toEqual(['b', 'c'])
    expect(marker()).toBe('c')
  })

  it('reconnects with growing waits and fills a 10-minute gap', async () => {
    const { feed, trail, marker, track } = setup([point('a', ago(700))])
    await tick()
    last().ready()
    await tick(40_000)
    last().onclose?.({ code: 1006 })
    await tick()
    expect(feed.state.get().connected).toBe(false)
    const started: number[] = []
    for (let i = 0; i < 7; i++) {
      const count = FakeSocket.all.length
      const from = Date.now()
      while (FakeSocket.all.length === count) await tick(500)
      started.push(Math.round((Date.now() - from) / 1000))
      last().onclose?.({ code: 1006 })
    }
    expect(started).toEqual([1, 2, 4, 8, 16, 30, 30])
    track.push(point('b', ago(60)), point('c', ago(30)))
    await tick(30_500)
    last().ready()
    await tick()
    expect(trail()).toEqual(['a', 'b', 'c'])
    expect(marker()).toBe('c')
  })

  it('treats 75 s of silence as a lost connection, but pings keep it', async () => {
    const { feed } = setup([])
    await tick()
    last().ready()
    await tick(60_000)
    last().message({ type: 'ping' })
    await tick(74_000)
    expect(feed.state.get().connected).toBe(true)
    const silent = last()
    await tick(1_000)
    expect(feed.state.get().connected).toBe(false)
    expect(silent.closed).toBe(true)
    await tick(1_000)
    expect(FakeSocket.all).toHaveLength(2)
  })

  it('on 4401 lets an ordinary request decide whether the token is bad', async () => {
    const { refused, fake } = setup([], { '/api/units': { units: [] } })
    await tick()
    last().onclose?.({ code: 4401 })
    await tick(1_000)
    expect(refused).not.toHaveBeenCalled()
    expect(FakeSocket.all).toHaveLength(2)
    fake.answers['/api/units'] = json({ error: 'invalid_token' }, 401)
    last().onclose?.({ code: 4401 })
    await tick()
    expect(refused).toHaveBeenCalledOnce()
  })

  it('asks the server again when the marker loses its point', async () => {
    const { fake, marker, track } = setup([point('a', ago(20)), point('b', ago(10))])
    await tick()
    last().ready()
    await tick()
    track.pop()
    last().message({ type: 'flags_changed', points: [{ id: 'b', flags: ['impossible_jump'] }] })
    expect(marker()).toBe('a')
    await tick(12_000)
    expect(fake.paths().filter((p) => p === '/api/latest')).toHaveLength(2)
    expect(marker()).toBe('a')
  })

  it('stops completely', async () => {
    const { feed, fake } = setup([])
    await tick()
    last().ready()
    await tick()
    feed.stop()
    const before = fake.requests.length
    await tick(600_000)
    expect(last().closed).toBe(true)
    expect(FakeSocket.all).toHaveLength(1)
    expect(fake.requests.length).toBe(before)
  })
})
