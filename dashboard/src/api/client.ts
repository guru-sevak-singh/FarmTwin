/** Read-only access to the backend: this client can only send GET (spec: view only). */
import { sleep, timeLimit } from '../lib/store'
import type { ServerMonitor } from './server'

const TIMEOUT_MS = 60_000
const RETRY_MS = 5_000
const MAX_TRIES = 5

/** The server answered, with an error. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message)
  }
}

/** No usable answer: asleep, starting, failing or no network. */
export class Unreachable extends Error {
  constructor() {
    super('The server could not be reached.')
  }
}

type Params = Record<string, string | number | boolean | null | undefined>
interface GetOptions {
  signal?: AbortSignal
  /** Wait for the server and try again when it can't be reached (the default). */
  retry?: boolean
}

export class ApiClient {
  /** Server time minus this computer's time, from the last answer. */
  clockOffsetMs = 0

  constructor(
    private readonly base: string,
    readonly token: string,
    private readonly server: ServerMonitor,
    private readonly onUnauthorized: () => void = () => {},
  ) {}

  now = (): number => Date.now() + this.clockOffsetMs

  async get<T>(path: string, params: Params = {}, options: GetOptions = {}): Promise<T> {
    const { signal, retry = true } = options
    for (let attempt = 1; ; attempt++) {
      await this.server.ensureUp(signal)
      try {
        return await this.once<T>(path, params, signal)
      } catch (e) {
        if (!(e instanceof Unreachable)) throw e
        this.server.markDown()
        // /health works but this request keeps failing: a real fault, so say so.
        if (!retry || attempt >= MAX_TRIES) throw e
        if (attempt > 1) await sleep(RETRY_MS, signal)
      }
    }
  }

  private async once<T>(path: string, params: Params, signal?: AbortSignal): Promise<T> {
    const query = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) if (v != null) query.set(k, String(v))
    const url = `${this.base}${path}${query.size ? `?${query}` : ''}`
    const limit = timeLimit(TIMEOUT_MS, signal)
    let response: Response
    let body: unknown
    try {
      response = await fetch(url, {
        headers: { Authorization: `Bearer ${this.token}` },
        signal: limit.signal,
        cache: 'no-store',
        credentials: 'omit',
      })
      if (response.status >= 500) throw new Unreachable()
      body = await response.json()
    } catch {
      signal?.throwIfAborted()
      throw new Unreachable()
    } finally {
      limit.done()
    }
    this.server.markUp()
    const date = Date.parse(response.headers.get('date') ?? '')
    if (!Number.isNaN(date)) this.clockOffsetMs = date - Date.now()
    if (response.ok) return body as T
    if (response.status === 401) this.onUnauthorized()
    const { error = 'error', message = `The server answered ${response.status}.` } = body as {
      error?: string
      message?: string
    }
    throw new ApiError(response.status, error, message)
  }
}
