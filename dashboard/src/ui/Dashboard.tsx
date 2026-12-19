import { useEffect, useMemo, useState } from 'react'
import type { ApiClient } from '../api/client'
import type { ServerMonitor } from '../api/server'
import { API_BASE, LIVE_AGE_MS } from '../config'
import { LiveFeed } from '../lib/live'
import { kindOf } from '../lib/machineKind'
import { DEFAULT_ZONE, formatAge, formatTime } from '../lib/time'
import { splitSegments } from '../lib/track'
import { FarmMap, type MapMachine } from '../map/FarmMap'
import type { TrackView } from '../map/scene'
import { FarmPanel } from './FarmPanel'
import { LivePanel } from './LivePanel'
import { TrackPanel } from './TrackPanel'
import { useFarmData, useNow, useStore, useTrack } from './hooks'

interface Props {
  api: ApiClient
  server: ServerMonitor
  paused: boolean
  onSignOut: () => void
}

type Tab = 'farm' | 'live' | 'track'
const TABS: [Tab, string][] = [
  ['farm', 'Farm'],
  ['live', 'Live'],
  ['track', 'Past track'],
]
const NONE: never[] = []

export function Dashboard({ api, server, paused, onSignOut }: Props) {
  const [tab, setTab] = useState<Tab>('farm')
  const [feed] = useState(
    () => new LiveFeed(`${API_BASE.replace(/^http/, 'ws')}/api/live`, api, server),
  )
  useEffect(() => {
    if (paused) return
    feed.start()
    return () => feed.stop()
  }, [feed, paused])

  const live = useStore(feed.state)
  const now = useNow(5_000, api.now)
  const { data, loading, error, refresh, choosePlan } = useFarmData(api)
  const zone = data?.farm?.timezone ?? DEFAULT_ZONE

  // --- land ------------------------------------------------------------------------------
  const [sectionId, setSectionId] = useState<string | null>(null)
  const plan = data?.plan ?? null
  const boundary = data?.farm?.boundary ?? null
  const sections = useMemo(() => plan?.sections.filter((s) => !s.removed_at) ?? NONE, [plan])
  const olderBoundary =
    (plan &&
      plan.farm_boundary_id !== boundary?.id &&
      data?.boundaries.find((b) => b.id === plan.farm_boundary_id)) ||
    null

  // --- machines --------------------------------------------------------------------------
  const machines = useMemo<MapMachine[]>(
    () =>
      live.points.devices().flatMap((id) => {
        const p = live.points.marker(id)
        if (!p) return []
        const device = live.devices.find((d) => d.id === id)
        const machine = live.machines.find((m) => m.id === device?.current_machine_id)
        const timeMs = p.t / 1000
        const isLive = now - timeMs <= LIVE_AGE_MS
        const recent = live.points.trail(id, now).flat()
        return {
          id,
          lon: p.lon,
          lat: p.lat,
          accuracy_m: p.accuracy_m,
          kind: kindOf(machine?.type),
          timeMs,
          path: (recent.length ? recent : [p]).map((q) => ({
            lon: q.lon,
            lat: q.lat,
            timeMs: q.t / 1000,
            speed_mps: q.speed_mps,
            bearing_deg: q.bearing_deg,
          })),
          live: isLive,
          label: machine?.name ?? device?.name ?? 'New device',
          note: isLive
            ? formatTime(p.recorded_at, zone).split(', ')[1]!
            : `last seen ${formatAge(now - timeMs)}`,
        }
      }),
    [live, now, zone],
  )
  const trails = useMemo(
    () => live.points.devices().flatMap((id) => live.points.trail(id, now)),
    [live, now],
  )

  // --- past track -------------------------------------------------------------------------
  const { track, load, cancel, clear } = useTrack(api)
  const [pointId, setPointId] = useState<string | null>(null)
  const points = track?.points ?? NONE
  const point = useMemo(() => points.find((p) => p.id === pointId) ?? null, [points, pointId])
  const trackLines = useMemo(() => splitSegments(points), [points])
  const flagged = useMemo(() => points.filter((p) => p.flags.length), [points])
  const trackView = useMemo<TrackView | null>(
    () => (points.length ? { lines: trackLines, flagged, selected: point } : null),
    [points, trackLines, flagged, point],
  )

  return (
    <div className="dashboard">
      <aside>
        <header>
          <h1>{data?.farm?.name ?? 'FarmTwin'}</h1>
          <button className="quiet" onClick={onSignOut}>
            Sign out
          </button>
        </header>
        <p className={`feed ${live.connected ? 'on' : 'off'}`} role="status">
          {live.connected ? 'Live feed connected' : 'Live feed not connected, trying again'}
        </p>
        <nav role="tablist">
          {TABS.map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </nav>
        {tab === 'farm' && (
          <FarmPanel
            api={api}
            data={data}
            loading={loading}
            error={error}
            zone={zone}
            sections={sections}
            olderBoundary={olderBoundary}
            sectionId={sectionId}
            onSection={setSectionId}
            onPlan={(id) => {
              setSectionId(null)
              choosePlan(id)
            }}
            onRefresh={() => void refresh()}
          />
        )}
        {tab === 'live' && <LivePanel live={live} machines={machines} zone={zone} />}
        {/* Kept alive, so a chosen range survives a look at another tab. */}
        <div hidden={tab !== 'track'}>
          {data && (
            <TrackPanel
              key={zone}
              api={api}
              devices={live.devices}
              machines={live.machines}
              zone={zone}
              track={track}
              segments={trackLines.length}
              point={point}
              onLoad={(query, title) => {
                setPointId(null)
                void load(query, title)
              }}
              onCancel={cancel}
              onClear={clear}
            />
          )}
        </div>
      </aside>
      <FarmMap
        boundary={boundary?.polygon ?? null}
        olderBoundary={olderBoundary?.polygon ?? null}
        sections={sections}
        selectedSection={sectionId}
        machines={machines}
        // The live trail would cover the past track, so only one is drawn at a time.
        trails={tab === 'track' && trackView ? NONE : trails}
        track={trackView}
        trackPoints={points}
        fitTrack={track && track.status !== 'loading' ? track.loadedAt : 0}
        onSection={(id) => {
          setSectionId(id)
          if (id) setTab('farm')
        }}
        onTrackPoint={(id) => {
          setPointId(id)
          setTab('track')
        }}
      />
    </div>
  )
}
