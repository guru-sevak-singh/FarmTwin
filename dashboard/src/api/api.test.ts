import { beforeEach, describe, expect, it, vi } from 'vitest'
import { loadTrack, splitSegments } from '../lib/track'
import { client, fakeServer, json, point } from '../test/helpers'
import { ApiError, Unreachable } from './client'
import { GIVE_UP_MS } from './server'

beforeEach(() => void vi.useFakeTimers())

describe('server state', () => {
  it('says it is waiting within 5 s of a hanging request, and recovers by itself', async () => {
    const fake = fakeServer({ '/health': 'hang', '/api/farm': { name: 'my farm' } })
    const { api, server } = client()
    const farm = api.get('/api/farm')
    await vi.advanceTimersByTimeAsync(4_900)
    expect(server.state.get().kind).toBe('waiting')
    expect(fake.paths()).toEqual(['/health'])
    fake.answers['/health'] = { status: 'ok' }
    await vi.advanceTimersByTimeAsync(70_000)
    await expect(farm).resolves.toEqual({ name: 'my farm' })
    expect(server.state.get().kind).toBe('ok')
  })

  it.each([
    ['503', json({}, 503)],
    ['a network error', new TypeError('Failed to fetch')],
    ['an HTML page from the host', new Response('<html>', { status: 200 })],
  ])('treats %s as not reachable yet, and keeps trying past 3 minutes', async (_, answer) => {
    const fake = fakeServer({ '/health': answer, '/api/farm': {} })
    const { api, server } = client()
    const farm = api.get('/api/farm')
    await vi.advanceTimersByTimeAsync(GIVE_UP_MS + 10_000)
    const state = server.state.get()
    expect(state.kind === 'waiting' && Date.now() - state.since).toBeGreaterThan(GIVE_UP_MS)
    const before = fake.requests.length
    await vi.advanceTimersByTimeAsync(10_000)
    expect(fake.requests.length).toBeGreaterThan(before)
    fake.answers['/health'] = { status: 'ok' }
    await vi.advanceTimersByTimeAsync(6_000)
    await expect(farm).resolves.toEqual({})
  })

  it('reports a fault when only one request keeps failing', async () => {
    fakeServer({ '/api/farm': new TypeError('Failed to fetch') })
    const { api } = client()
    const result = expect(api.get('/api/farm')).rejects.toBeInstanceOf(Unreachable)
    await vi.advanceTimersByTimeAsync(60_000)
    await result
  })

  it('sends nothing while paused', async () => {
    const fake = fakeServer({ '/health': new TypeError(), '/api/farm': {} })
    const { api, server } = client()
    const farm = api.get('/api/farm')
    await vi.advanceTimersByTimeAsync(20_000)
    server.pause()
    const before = fake.requests.length
    fake.answers['/health'] = { status: 'ok' }
    await vi.advanceTimersByTimeAsync(3_600_000)
    expect(fake.requests.length).toBe(before)
    server.resume()
    await vi.advanceTimersByTimeAsync(0)
    await expect(farm).resolves.toEqual({})
  })
})

describe('client', () => {
  it('sends GET with the token in the header, never in the address', async () => {
    const fake = fakeServer({ '/api/farm': {} })
    await client().api.get('/api/farm', { a: 1, b: null })
    const { url, init } = fake.requests.at(-1)!
    expect(init.method ?? 'GET').toBe('GET')
    expect(init.headers).toEqual({ Authorization: 'Bearer fta_secret' })
    expect(url.href).toBe('https://api.test/api/farm?a=1')
  })

  it('reports a 401 at once, with the server code', async () => {
    fakeServer({ '/api/farm': json({ error: 'invalid_token', message: 'no' }, 401) })
    const refused = vi.fn()
    const error = await client(refused).api.get('/api/farm').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 401, code: 'invalid_token' })
    expect(refused).toHaveBeenCalledOnce()
  })

  it('corrects a wrong computer clock from the server date', async () => {
    vi.setSystemTime('2026-12-19T12:00:00Z')
    fakeServer({ '/api/farm': json({}, 200, { date: 'Sat, 19 Dec 2026 10:00:00 GMT' }) })
    const { api } = client()
    await api.get('/api/farm')
    expect(new Date(api.now()).toISOString()).toBe('2026-12-19T10:00:00.000Z')
  })
})

describe('track', () => {
  const query = { kind: 'machine', id: 'm1', from: 'F', to: 'T', clean: true } as const
  const total = 25_000
  const page = (url: URL) => {
    const start = Number(url.searchParams.get('cursor') ?? 0)
    const end = Math.min(start + Number(url.searchParams.get('limit')), total)
    const points = []
    for (let i = start; i < end; i++) points.push(point(`p${i}`, 'x'))
    return { points, next_cursor: end < total ? String(end) : null }
  }

  it('loads 25,000 points in 3 pages, once each and in order', async () => {
    const fake = fakeServer({ '/api/history/points': page })
    const progress: number[] = []
    const points = await loadTrack(client().api, query, new AbortController().signal, (p) =>
      progress.push(p.length),
    )
    expect(points.map((p) => p.id)).toEqual(Array.from({ length: total }, (_, i) => `p${i}`))
    expect(progress).toEqual([10_000, 20_000, 25_000])
    const history = fake.requests.filter((r) => r.url.pathname === '/api/history/points')
    expect(history).toHaveLength(3)
    expect(history[0]!.url.search).toBe('?machine_id=m1&from=F&to=T&clean=true&limit=10000')
  })

  it('fails, keeping the first page as progress, when a later page fails', async () => {
    fakeServer({
      '/api/history/points': (url: URL) =>
        url.searchParams.has('cursor') ? new TypeError('gone') : page(url),
    })
    let shown = 0
    const loading = loadTrack(client().api, query, new AbortController().signal, (p) => {
      shown = p.length
    })
    await expect(loading).rejects.toBeInstanceOf(Unreachable)
    expect(shown).toBe(10_000)
  })

  it('can be cancelled', async () => {
    fakeServer({ '/api/history/points': 'hang' })
    const stop = new AbortController()
    const loading = loadTrack(client().api, query, stop.signal)
    setTimeout(() => stop.abort(), 100)
    const result = expect(loading).rejects.toMatchObject({ name: 'AbortError' })
    await vi.advanceTimersByTimeAsync(100)
    await result
  })

  it('splits only where the server says a segment starts', () => {
    const lines = splitSegments([true, false, true, false, false].map((s) => ({ segment_start: s })))
    expect(lines.map((l) => l.length)).toEqual([2, 3])
  })
})
