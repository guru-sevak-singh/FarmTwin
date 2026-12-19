/**
 * The live connection and the data behind the live view (design D6).
 *
 * On every (re)connect: open the socket, wait for "ready", then fetch, then replay what
 * arrived meanwhile. Subscribing first means nothing falls between the two.
 */
import type { ApiClient } from '../api/client'
import type { ServerMonitor } from '../api/server'
import type { Device, LiveMessage, Machine, Point } from '../api/types'
import { TRAIL_MS } from '../config'
import { LivePoints } from './points'
import { Store, sleep } from './store'
import { loadTrack } from './track'

const SILENCE_MS = 75_000
const MAX_WAIT_MS = 30_000
const STABLE_MS = 30_000
const RESYNC_EVERY_MS = 10_000
const CLOSE_UNAUTHORIZED = 4401

export interface LiveState {
  connected: boolean
  /** False until the first fetch is done. */
  loaded: boolean
  devices: Device[]
  machines: Machine[]
  points: LivePoints
  /** Goes up with every change, since `points` is changed in place. */
  version: number
}

export class LiveFeed {
  readonly state = new Store<LiveState>({
    connected: false,
    loaded: false,
    devices: [],
    machines: [],
    points: new LivePoints(),
    version: 0,
  })
  private running: AbortController | null = null
  /** Messages received while a fetch is under way, replayed on its result. */
  private pending: LiveMessage[] | null = null
  private syncWanted = false

  constructor(
    private readonly url: string,
    private readonly api: ApiClient,
    private readonly server: ServerMonitor,
  ) {}

  start(): void {
    if (this.running) return
    this.running = new AbortController()
    void this.run(this.running.signal).catch(() => {}) // ends only when stopped
  }

  stop(): void {
    this.running?.abort()
    this.running = null
    this.update({ connected: false })
  }

  private update(change: Partial<LiveState>): void {
    const s = this.state.get()
    this.state.set({ ...s, ...change, version: s.version + 1 })
  }

  private async run(stopped: AbortSignal): Promise<void> {
    let wait = 1_000
    while (!stopped.aborted) {
      await this.server.ensureUp(stopped)
      const started = Date.now()
      const code = await this.connection(stopped)
      if (stopped.aborted) return
      this.update({ connected: false })
      this.server.markDown()
      // 4401 is a wrong token or a slow sign-in: only an ordinary request can tell (a 401
      // there signs the user out).
      if (code === CLOSE_UNAUTHORIZED) await this.api.get('/api/units').catch(() => {})
      if (Date.now() - started > STABLE_MS) wait = 1_000
      await sleep(wait, stopped)
      wait = Math.min(wait * 2, MAX_WAIT_MS)
    }
  }

  /** One socket from open to close; resolves with the close code. */
  private connection(stopped: AbortSignal): Promise<number> {
    return new Promise((resolve) => {
      const ws = new WebSocket(this.url)
      const ended = new AbortController()
      let silence: ReturnType<typeof setTimeout>
      const end = (code: number) => {
        if (ended.signal.aborted) return
        clearTimeout(silence)
        stopped.removeEventListener('abort', onStop)
        ended.abort()
        this.pending = null
        this.syncWanted = false
        ws.close()
        resolve(code)
      }
      const onStop = () => end(1000)
      const heard = () => {
        clearTimeout(silence)
        silence = setTimeout(() => end(1006), SILENCE_MS)
      }
      stopped.addEventListener('abort', onStop)
      heard()
      ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: this.api.token }))
      ws.onclose = (e) => end(e.code)
      ws.onmessage = (e) => {
        if (ended.signal.aborted) return
        heard()
        const message = JSON.parse(String(e.data)) as LiveMessage
        if (message.type === 'ready') {
          this.update({ connected: true })
          this.syncWanted = true
          void this.syncLoop(ended.signal).catch(() => end(1006))
        } else {
          const ask = this.apply(this.state.get().points, message)
          if (this.pending) this.pending.push(message) // judged again when the fetch is done
          else if (ask) this.syncWanted = true
          this.update({})
        }
      }
    })
  }

  /** Fetches whenever something asks for it, at most every 10 seconds. */
  private async syncLoop(signal: AbortSignal): Promise<void> {
    for (;;) {
      if (this.syncWanted) {
        this.syncWanted = false
        await this.sync(signal)
        await sleep(RESYNC_EVERY_MS, signal)
      } else await sleep(1_000, signal)
    }
  }

  private async sync(signal: AbortSignal): Promise<void> {
    this.pending = []
    const options = { signal }
    const [{ devices }, { machines }, { latest }] = await Promise.all([
      this.api.get<{ devices: Device[] }>('/api/devices', {}, options),
      this.api.get<{ machines: Machine[] }>('/api/machines', {}, options),
      this.api.get<{ latest: Point[] }>('/api/latest', {}, options),
    ])
    const now = this.api.now()
    const from = new Date(now - TRAIL_MS).toISOString()
    const to = new Date(now + 10 * 60_000).toISOString() // phones' clocks may run ahead
    const recent = devices.filter((d) => d.last_recorded_at && d.last_recorded_at >= from)
    const tracks = await Promise.all(
      recent.map((d) =>
        loadTrack(this.api, { kind: 'device', id: d.id, from, to, clean: true }, signal),
      ),
    )
    signal.throwIfAborted()
    const points = new LivePoints()
    points.add([...latest, ...tracks.flat()], now)
    const replay = this.pending ?? []
    this.pending = null
    this.update({ devices, machines, points, loaded: true })
    for (const m of replay) if (this.apply(points, m)) this.syncWanted = true
    this.update({})
  }

  /** True when the server must be asked again. */
  private apply(points: LivePoints, message: LiveMessage): boolean {
    if (message.type === 'flags_changed') return points.setFlags(message.points)
    if (message.type !== 'points') return false
    points.add(message.points, this.api.now())
    const known = new Set(this.state.get().devices.map((d) => d.id))
    return message.points.some((p) => !known.has(p.device_id))
  }
}
