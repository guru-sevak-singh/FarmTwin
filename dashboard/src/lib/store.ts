/** A value that React (through useSyncExternalStore) and plain code can both watch. */
export class Store<T> {
  private listeners = new Set<() => void>()
  constructor(private value: T) {}
  get = (): T => this.value
  set(value: T): void {
    if (Object.is(value, this.value)) return
    this.value = value
    for (const l of [...this.listeners]) l()
  }
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }
}

export function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason)
    const onAbort = () => {
      clearTimeout(timer)
      reject(signal!.reason)
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

/** A signal that aborts after `ms`, or with `signal`. Call done() when finished. */
export function timeLimit(ms: number, signal?: AbortSignal) {
  const limit = new AbortController()
  const timer = setTimeout(() => limit.abort(new Error('timeout')), ms)
  return {
    signal: signal ? AbortSignal.any([signal, limit.signal]) : limit.signal,
    done: () => clearTimeout(timer),
  }
}
