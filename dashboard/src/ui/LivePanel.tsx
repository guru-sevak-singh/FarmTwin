import type { LiveState } from '../lib/live'
import { formatTime } from '../lib/time'
import type { MapMachine } from '../map/FarmMap'

interface Props {
  live: LiveState
  machines: MapMachine[]
  zone: string
}

export function LivePanel({ live, machines, zone }: Props) {
  if (!live.loaded) return <p>Loading positions…</p>
  const without = live.devices.filter((d) => !machines.some((m) => m.id === d.id))
  return (
    <section>
      <h2>Machines</h2>
      {live.devices.length === 0 && <p>No phone has been registered yet.</p>}
      <ul className="cards">
        {machines.map((m) => (
          <li key={m.id}>
            <strong>{m.label}</strong>{' '}
            <span className={`badge ${m.live ? 'live' : 'old'}`}>{m.live ? 'Live' : 'Not live'}</span>
            <br />
            Position from {formatTime(new Date(m.timeMs).toISOString(), zone)}
            {!m.live && <> ({m.note})</>}
            <br />
            Accuracy {m.accuracy_m === null ? 'unknown' : `± ${m.accuracy_m.toFixed(1)} m`}
          </li>
        ))}
        {without.map((d) => (
          <li key={d.id}>
            <strong>{d.name}</strong>
            <br />
            No position yet
          </li>
        ))}
      </ul>
      <p className="hint">
        The machines on the map are drawings. They follow the phone's GPS points, but the phone
        cannot tell whether a tool is switched on, lowered or loaded.
      </p>
      <p className="hint">The line on the map is the last hour. Times are in {zone}.</p>
    </section>
  )
}
