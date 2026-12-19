/**
 * Is the backend answering? (design D7)
 *
 * A sleeping, starting or failing server can look like a hanging request, a 502/503 or a
 * network error. All of them mean "not reachable yet", and the public /health is polled
 * until it answers. While paused (a forgotten hidden tab) nothing is sent at all.
 */
import { Store, sleep, timeLimit } from '../lib/store'

export type ServerState = { kind: 'ok' } | { kind: 'waiting'; since: number }

const SLOW_MS = 3_000
const POLL_MS = 5_000
const TIMEOUT_MS = 60_000
const FRESH_MS = 60_000
export const GIVE_UP_MS = 3 * 60_000

export class ServerMonitor {
  readonly state = new Store<ServerState>({ kind: 'ok' })
  private lastOk = -Infinity
  private loop: Promise<void> | null = null
  private paused = false
  private wakeUp: (() => void)[] = []
  private ping: AbortController | null = null

  constructor(private readonly base: string) {}

  /** Resolves once the server is known to answer; rejects only when `signal` aborts. */
  async ensureUp(signal?: AbortSignal): Promise<void> {
    signal?.throwIfAborted()
    if (!this.paused && Date.now() - this.lastOk < FRESH_MS) return
    this.loop ??= this.wait().finally(() => (this.loop = null))
    const loop = this.loop
    if (!signal) return loop
    await new Promise<void>((resolve, reject) => {
      const onAbort = () => reject(signal.reason)
      signal.addEventListener('abort', onAbort, { once: true })
      void loop.then(() => {
        signal.removeEventListener('abort', onAbort)
        resolve()
      })
    })
  }

  markUp(): void {
    this.lastOk = Date.now()
  }

  markDown(): void {
    this.lastOk = -Infinity
  }

  pause(): void {
    this.paused = true
    this.ping?.abort()
  }

  resume(): void {
    this.paused = false
    this.lastOk = -Infinity // it may have gone to sleep meanwhile
    for (const wake of this.wakeUp.splice(0)) wake()
  }

  private async wait(): Promise<void> {
    for (;;) {
      if (this.paused) {
        this.state.set({ kind: 'ok' }) // nobody is looking; start the count again on return
        await new Promise<void>((resolve) => this.wakeUp.push(resolve))
      }
      const since = Date.now()
      const slow = setTimeout(() => this.state.set({ kind: 'waiting', since }), SLOW_MS)
      try {
        while (!this.paused) {
          if (await this.healthy()) {
            this.markUp()
            this.state.set({ kind: 'ok' })
            return
          }
          if (this.paused) break
          clearTimeout(slow)
          if (this.state.get().kind === 'ok') this.state.set({ kind: 'waiting', since })
          await sleep(POLL_MS)
        }
      } finally {
        clearTimeout(slow)
      }
    }
  }

  private async healthy(): Promise<boolean> {
    this.ping = new AbortController()
    const limit = timeLimit(TIMEOUT_MS, this.ping.signal)
    try {
      const r = await fetch(`${this.base}/health`, { signal: limit.signal, cache: 'no-store' })
      return r.ok && (await r.json()).status === 'ok'
    } catch {
      return false
    } finally {
      limit.done()
    }
  }
}
