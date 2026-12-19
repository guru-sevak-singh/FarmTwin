import { useEffect, useState } from 'react'
import type { ApiClient } from '../api/client'
import type { Area, FarmBoundary, Section, SectionEvent } from '../api/types'
import { NO_STATUS, STATUS, areaLines, statusOf, words } from '../lib/plans'
import { formatTime } from '../lib/time'
import type { FarmData } from './hooks'

interface Props {
  api: ApiClient
  data: FarmData | null
  loading: boolean
  error: string | null
  zone: string
  /** Not removed. */
  sections: Section[]
  olderBoundary: FarmBoundary | null
  sectionId: string | null
  onSection: (id: string | null) => void
  onPlan: (id: string) => void
  onRefresh: () => void
}

export function FarmPanel(props: Props) {
  const { api, data, loading, error, zone, sections, olderBoundary, sectionId } = props
  const [archived, setArchived] = useState(false)
  const freshness = (
    <div className="freshness">
      {data && <>As of {formatTime(new Date(data.loadedAt).toISOString(), zone)}. </>}
      <button className="quiet" onClick={props.onRefresh} disabled={loading}>
        {loading ? 'Loading…' : 'Refresh'}
      </button>
      {error && (
        <p className="error" role="alert">
          Could not load the farm{data ? '; showing the earlier data' : ''}. {error}
        </p>
      )}
    </div>
  )
  if (!data) return freshness
  const { farm, plans, plan } = data
  const selected = sections.find((s) => s.id === sectionId)
  return (
    <section>
      {freshness}
      <h2>Farm boundary</h2>
      {farm?.boundary ? (
        <>
          <p>
            Version {farm.boundary.version}, recorded{' '}
            {formatTime(farm.boundary.created_at, zone, false)}
          </p>
          <AreaList area={farm.boundary.area} />
        </>
      ) : (
        <p>No boundary has been recorded yet. Walk it with the phone.</p>
      )}

      <h2>Season plan</h2>
      {plans.length === 0 ? (
        <p>No plans yet. Make one on the phone.</p>
      ) : (
        <>
          <select
            aria-label="Season plan"
            value={plan?.id ?? ''}
            onChange={(e) => props.onPlan(e.target.value)}
          >
            {!plan && <option value="">Choose a plan</option>}
            {plans
              .filter((p) => archived || !p.archived || p.id === plan?.id)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {`${p.name} (${words(p.season_type)} ${p.agricultural_year}${p.archived ? ', archived' : ''})`}
                </option>
              ))}
          </select>
          <label className="check">
            <input
              type="checkbox"
              checked={archived}
              onChange={(e) => setArchived(e.target.checked)}
            />
            Show archived plans
          </label>
        </>
      )}
      {plan && (plan.start_date || plan.end_date) && (
        <p>
          {plan.start_date ?? '…'} to {plan.end_date ?? '…'}
        </p>
      )}
      {plan && olderBoundary && (
        <p className="note">
          This plan was made with older boundary version {olderBoundary.version}, drawn as a dashed
          purple line.
        </p>
      )}

      {plan && (
        <>
          <h2>Sections</h2>
          {sections.length === 0 && <p>This plan has no sections.</p>}
          <ul className="sections">
            {sections.map((s) => {
              const status = statusOf(s.current_status?.status)
              return (
                <li key={s.id}>
                  <button
                    aria-pressed={s.id === sectionId}
                    onClick={() => props.onSection(s.id === sectionId ? null : s.id)}
                  >
                    <Swatch colour={status.colour} /> <strong>{s.name || 'Unnamed'}</strong>{' '}
                    {s.crop} · {status.label}
                  </button>
                </li>
              )
            })}
          </ul>
          {selected && <SectionDetails key={selected.id} api={api} section={selected} zone={zone} />}
          <h3>Colours</h3>
          <ul className="legend">
            {[...Object.values(STATUS), NO_STATUS].map((s) => (
              <li key={s.label}>
                <Swatch colour={s.colour} /> {s.label}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Swatch({ colour }: { colour: string }) {
  return <span className="swatch" style={{ background: colour }} aria-hidden="true" />
}

function AreaList({ area }: { area: Area }) {
  return (
    <ul className="area">
      {areaLines(area).map((a) => (
        <li key={a}>{a}</li>
      ))}
    </ul>
  )
}

interface DetailsProps {
  api: ApiClient
  section: Section
  zone: string
}

function SectionDetails({ api, section, zone }: DetailsProps) {
  const { current_status: current } = section
  const [open, setOpen] = useState(false)
  return (
    <div className="details" aria-label="Section details" role="region">
      <h3>{section.name || 'Unnamed section'}</h3>
      <dl>
        <dt>Crop</dt>
        <dd>{section.crop}</dd>
        <dt>Purpose</dt>
        <dd>{words(section.purpose)}</dd>
        <dt>Status</dt>
        <dd>
          {statusOf(current?.status).label}
          {current && `, ${formatTime(current.happened_at, zone, false)}`}
        </dd>
        <dt>Share of farm</dt>
        <dd>{section.share_of_farm_pct}%</dd>
        <dt>Area</dt>
        <dd>
          <AreaList area={section.area} />
        </dd>
      </dl>
      <button className="quiet" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Hide status history' : 'Show status history'}
      </button>
      {/* A new status on the section loads the history again. */}
      {open && (
        <History
          key={`${current?.status} ${current?.happened_at}`}
          api={api}
          sectionId={section.id}
          zone={zone}
        />
      )}
    </div>
  )
}

interface HistoryProps {
  api: ApiClient
  sectionId: string
  zone: string
}

function History({ api, sectionId, zone }: HistoryProps) {
  const [events, setEvents] = useState<SectionEvent[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    const stop = new AbortController()
    const path = `/api/sections/${sectionId}/events`
    api
      .get<{ events: SectionEvent[] }>(path, {}, { signal: stop.signal })
      .then((r) => setEvents(r.events))
      .catch((e: Error) => {
        if (!stop.signal.aborted) setError(e.message)
      })
    return () => stop.abort()
  }, [api, sectionId])
  if (error)
    return (
      <p className="error" role="alert">
        {error}
      </p>
    )
  if (!events) return <p>Loading…</p>
  if (events.length === 0) return <p>Nothing has been recorded.</p>
  const name = (id: string) => statusOf(events.find((e) => e.id === id)?.status).label
  return (
    <ol className="history">
      {events.map((e) => (
        <li key={e.id} className={e.retracted ? 'retracted' : undefined}>
          <strong>
            {e.retracts ? `Correction: “${name(e.retracts)}” taken back` : statusOf(e.status).label}
          </strong>
          {e.retracted && ' (retracted)'}
          {!e.retracts && <div>Happened {formatTime(e.happened_at, zone, false)}</div>}
          <div>Entered {formatTime(e.entered_at, zone, false)}</div>
          {e.note && <div>Note: {e.note}</div>}
        </li>
      ))}
    </ol>
  )
}
