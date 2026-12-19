import { vi } from 'vitest'
import { ApiClient } from '../api/client'
import { ServerMonitor } from '../api/server'
import type { Point, TrackPoint } from '../api/types'

export const BASE = 'https://api.test'

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers })
}

type Answer = unknown | Response | Error | ((url: URL) => unknown)

/** A fake server: path → answer. Errors are network errors; plain values are 200 JSON. */
export function fakeServer(answers: Record<string, Answer>) {
  const requests: { url: URL; init: RequestInit }[] = []
  vi.stubGlobal('fetch', async (input: string, init: RequestInit = {}) => {
    const url = new URL(input)
    requests.push({ url, init })
    init.signal?.throwIfAborted()
    const all: Record<string, Answer> = { '/health': { status: 'ok' }, ...answers }
    let answer = all[url.pathname]
    if (typeof answer === 'function') answer = await (answer as (url: URL) => unknown)(url)
    if (answer === 'hang')
      return new Promise((_, reject) =>
        init.signal?.addEventListener('abort', () => reject(init.signal!.reason)),
      )
    if (answer instanceof Error) throw answer
    if (answer instanceof Response) return answer.clone()
    if (answer === undefined) return json({ error: 'not_found', message: 'No such path' }, 404)
    return json(answer)
  })
  return { requests, paths: () => requests.map((r) => r.url.pathname), answers }
}

export function client(onUnauthorized = () => {}) {
  const server = new ServerMonitor(BASE)
  return { server, api: new ApiClient(BASE, 'fta_secret', server, onUnauthorized) }
}

export function point(id: string, recorded_at: string, more: Partial<TrackPoint> = {}): TrackPoint {
  return {
    id,
    device_id: 'd1',
    machine_id: null,
    recorded_at,
    lat: 30.7,
    lon: 76.7,
    accuracy_m: 4,
    speed_mps: null,
    bearing_deg: null,
    flags: [],
    segment_start: false,
    ...more,
  } satisfies Point & { segment_start: boolean }
}
