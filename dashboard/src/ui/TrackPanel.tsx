import { type FormEvent, useEffect, useState } from 'react'
import type { ApiClient } from '../api/client'
import type { Device, Located, Machine, TrackPoint } from '../api/types'
import { words } from '../lib/plans'
import { checkRange, formatTime, todayRange } from '../lib/time'
import type { TrackQuery } from '../lib/track'
import type { TrackState } from './hooks'

interface Props {
  api: ApiClient
  devices: Device[]
  machines: Machine[]
  zone: string
  track: TrackState | null
  segments: number
  point: TrackPoint | null
  onLoad: (query: TrackQuery, title: string) => void
  onCancel: () => void
  onClear: () => void
}

const count = (n: number) => `${n.toLocaleString('en-IN')} point${n === 1 ? '' : 's'}`

export function TrackPanel(props: Props) {
  const { api, devices, machines, zone, track, point } = props
  const [range, setRange] = useState(() => todayRange(zone, api.now()))
  const [picked, setPicked] = useState('')
  const [problem, setProblem] = useState<string | null>(null)

  const options = [
    ...machines.map((m) => ({ value: `machine:${m.id}`, label: m.name, group: 'Machines' })),
    ...devices.map((d) => ({ value: `device:${d.id}`, label: d.name, group: 'Phones' })),
  ]
  const choice = options.find((o) => o.value === picked) ?? options[0]

  function submit(e: FormEvent) {
    e.preventDefault()
    if (!choice) return
    const checked = checkRange(range.from, range.to, zone)
    if (!checked.ok) return setProblem(checked.reason)
    setProblem(null)
    const [kind, id] = choice.value.split(':') as ['machine' | 'device', string]
    const { from, to } = checked
    props.onLoad({ kind, id, from, to, clean: track?.query.clean ?? true }, choice.label)
  }

  return (
    <section>
      <form className="range" onSubmit={submit} noValidate>
        <label>
          Machine or phone
          <select value={choice?.value ?? ''} onChange={(e) => setPicked(e.target.value)}>
            {['Machines', 'Phones'].map((group) => (
              <optgroup key={group} label={group}>
                {options
                  .filter((o) => o.group === group)
                  .map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
              </optgroup>
            ))}
          </select>
        </label>
        <label>
          From
          <input
            type="datetime-local"
            value={range.from}
            onChange={(e) => setRange({ ...range, from: e.target.value })}
          />
        </label>
        <label>
          To
          <input
            type="datetime-local"
            value={range.to}
            onChange={(e) => setRange({ ...range, to: e.target.value })}
          />
        </label>
        <p className="hint">Times are in the farm’s time zone, {zone}. At most 31 days.</p>
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
        <button type="submit" disabled={!choice}>
          Show track
        </button>
      </form>
      {track && <TrackResult {...props} track={track} />}
      {track && point && <PointDetails key={point.id} api={api} point={point} zone={zone} />}
    </section>
  )
}

function TrackResult(props: Props & { track: TrackState }) {
  const { track, zone, segments } = props
  const { query, points, status } = track
  const again = () => props.onLoad(query, track.title)
  const flagged = points.filter((p) => p.flags.length > 0).length
  return (
    <div className="track" aria-label="Track" role="region">
      <h2>{track.title}</h2>
      <p>
        {formatTime(query.from, zone, false)} to {formatTime(query.to, zone, false)}
      </p>
      <label className="check">
        <input
          type="checkbox"
          checked={!query.clean}
          onChange={(e) => props.onLoad({ ...query, clean: !e.target.checked }, track.title)}
        />
        Show every raw point, also the doubtful ones
      </label>
      {status === 'loading' && (
        <p role="status">
          Loading… {count(points.length)} so far{' '}
          <button className="quiet" onClick={props.onCancel}>
            Cancel
          </button>
        </p>
      )}
      {status === 'incomplete' && (
        <p className="error" role="alert">
          Not complete: only the first {count(points.length)} are shown. {track.error}{' '}
          <button className="quiet" onClick={again}>
            Try again
          </button>
        </p>
      )}
      {status === 'complete' && points.length === 0 && (
        <p role="status">No points in this period.</p>
      )}
      {status === 'complete' && points.length > 0 && (
        <p role="status">
          {count(points.length)} in {segments} line{segments === 1 ? '' : 's'}
          {!query.clean && `, ${flagged} flagged (crosses)`}. Click a point on the map for its
          details.
        </p>
      )}
      {status !== 'loading' && (
        <p className="hint">
          Loaded {formatTime(new Date(track.loadedAt).toISOString(), zone)}.{' '}
          <button className="quiet" onClick={again}>
            Reload
          </button>{' '}
          <button className="quiet" onClick={props.onClear}>
            Remove from map
          </button>
        </p>
      )}
    </div>
  )
}

interface PointProps {
  api: ApiClient
  point: TrackPoint
  zone: string
}

/** A value the phone did not send is unknown, never zero. */
const known = (value: number | null, show: (v: number) => string) =>
  value === null ? 'Unknown' : show(value)

function place(where: Located): string {
  if (where.sections.length)
    return where.sections
      .map((s) => `${s.section_name || 'Unnamed'} (plan ${s.plan_name})`)
      .join(', ')
  return where.in_farm
    ? 'On the farm, in no section of a plan running at that time'
    : 'Outside the farm'
}

export function PointDetails({ api, point, zone }: PointProps) {
  const [where, setWhere] = useState<string>('Looking…')
  useEffect(() => {
    const stop = new AbortController()
    api
      .get<Located>('/api/locate', { point_id: point.id }, { signal: stop.signal })
      .then((r) => setWhere(place(r)))
      .catch((e: Error) => {
        if (!stop.signal.aborted) setWhere(`Could not look it up. ${e.message}`)
      })
    return () => stop.abort()
  }, [api, point.id])
  return (
    <div className="details" aria-label="Point details" role="region">
      <h3>Point</h3>
      <dl>
        <dt>Time</dt>
        <dd>
          {formatTime(point.recorded_at, zone)} ({zone})
        </dd>
        <dt>Position</dt>
        <dd>
          {point.lat}, {point.lon}
        </dd>
        <dt>Accuracy</dt>
        <dd>{known(point.accuracy_m, (v) => `± ${v.toFixed(1)} m`)}</dd>
        <dt>Speed</dt>
        <dd>{known(point.speed_mps, (v) => `${(v * 3.6).toFixed(1)} km/h`)}</dd>
        <dt>Flags</dt>
        <dd>{point.flags.length ? point.flags.map(words).join(', ') : 'None'}</dd>
        <dt>Section</dt>
        <dd>{where}</dd>
      </dl>
    </div>
  )
}
