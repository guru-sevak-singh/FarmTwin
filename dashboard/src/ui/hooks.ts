import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { type ApiClient, ApiError } from '../api/client'
import type { Farm, FarmBoundary, Plan, PlanSummary, TrackPoint } from '../api/types'
import { HIDDEN_PAUSE_MS } from '../config'
import { firstChoice } from '../lib/plans'
import type { Store } from '../lib/store'
import { DEFAULT_ZONE } from '../lib/time'
import { type TrackQuery, loadTrack } from '../lib/track'

export function useStore<T>(store: Store<T>): T {
  return useSyncExternalStore(store.subscribe, store.get)
}

/** A clock that ticks, for ages and waiting times. */
export function useNow(everyMs: number, now: () => number = Date.now): number {
  const [value, setValue] = useState(now)
  useEffect(() => {
    const timer = setInterval(() => setValue(now()), everyMs)
    return () => clearInterval(timer)
  }, [everyMs, now])
  return value
}

/** True once the tab has been hidden for 5 minutes, until it is shown again. */
export function usePaused(): boolean {
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    const changed = () => {
      clearTimeout(timer)
      if (document.hidden) timer = setTimeout(() => setPaused(true), HIDDEN_PAUSE_MS)
      else setPaused(false)
    }
    changed()
    document.addEventListener('visibilitychange', changed)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', changed)
    }
  }, [])
  return paused
}

const isAbort = (e: unknown) => e instanceof DOMException && e.name === 'AbortError'
const text = (e: unknown) => (e instanceof Error ? e.message : String(e))

// --- farm, plans and sections (spec dashboard-farm-view) ---------------------------------

export interface FarmData {
  farm: Farm | null
  boundaries: FarmBoundary[]
  plans: PlanSummary[]
  plan: Plan | null
  loadedAt: number
}

export function useFarmData(api: ApiClient) {
  const [data, setData] = useState<FarmData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const chosen = useRef<string | null>(null)
  const running = useRef<AbortController | null>(null)

  const load = useCallback(async () => {
    running.current?.abort()
    const stop = (running.current = new AbortController())
    const options = { signal: stop.signal }
    setLoading(true)
    try {
      const farm = await api.get<Farm>('/api/farm', {}, options).catch((e: unknown) => {
        if (e instanceof ApiError && e.code === 'farm_not_found') return null
        throw e
      })
      const [{ boundaries }, { plans }] = await Promise.all([
        api.get<{ boundaries: FarmBoundary[] }>('/api/farm/boundaries', {}, options),
        api.get<{ plans: PlanSummary[] }>('/api/plans', { include_archived: true }, options),
      ])
      const wanted =
        plans.find((p) => p.id === chosen.current) ??
        firstChoice(plans, farm?.timezone ?? DEFAULT_ZONE, api.now())
      const plan = wanted ? await api.get<Plan>(`/api/plans/${wanted.id}`, {}, options) : null
      stop.signal.throwIfAborted()
      setData({ farm, boundaries, plans, plan, loadedAt: api.now() })
      setError(null)
      setLoading(false)
    } catch (e) {
      if (stop.signal.aborted) return // replaced by a newer load
      setError(text(e)) // the earlier data stays, with its time
      setLoading(false)
    }
  }, [api])

  const choosePlan = useCallback(
    (id: string) => {
      chosen.current = id
      void load()
    },
    [load],
  )

  useEffect(() => {
    // Deferred a moment, so quickly switching tabs back and forth loads once.
    let timer = setTimeout(() => void load())
    const shown = () => {
      clearTimeout(timer)
      if (!document.hidden) timer = setTimeout(() => void load(), 300)
    }
    document.addEventListener('visibilitychange', shown)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', shown)
      running.current?.abort()
    }
  }, [load])

  return { data, loading, error, refresh: load, choosePlan }
}

// --- past tracks (spec dashboard-track-history) ------------------------------------------

export interface TrackState {
  query: TrackQuery
  title: string
  points: TrackPoint[]
  status: 'loading' | 'complete' | 'incomplete'
  error: string | null
  loadedAt: number
}

export function useTrack(api: ApiClient) {
  const [track, setTrack] = useState<TrackState | null>(null)
  const running = useRef<AbortController | null>(null)
  useEffect(() => () => running.current?.abort(), [])

  const load = useCallback(
    async (query: TrackQuery, title: string): Promise<void> => {
      running.current?.abort()
      const stop = (running.current = new AbortController())
      let points: TrackPoint[] = []
      const show = (status: TrackState['status'], error: string | null = null) =>
        setTrack({ query, title, points, status, error, loadedAt: api.now() })
      show('loading')
      try {
        await loadTrack(api, query, stop.signal, (p) => {
          points = p
          if (!stop.signal.aborted) show('loading')
        })
        if (!stop.signal.aborted) show('complete')
      } catch (e) {
        if (running.current !== stop) return // replaced by a newer load
        show('incomplete', isAbort(e) ? 'Cancelled.' : text(e))
      }
    },
    [api],
  )
  const cancel = useCallback(() => running.current?.abort(), [])
  const clear = useCallback(() => {
    running.current?.abort()
    running.current = null
    setTrack(null)
  }, [])
  return { track, load, cancel, clear }
}
