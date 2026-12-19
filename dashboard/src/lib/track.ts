/** Loading a past track, page by page (design D8). */
import type { ApiClient } from '../api/client'
import type { TrackPoint } from '../api/types'

export interface TrackQuery {
  kind: 'machine' | 'device'
  id: string
  /** UTC. */
  from: string
  to: string
  clean: boolean
}

interface Page {
  points: TrackPoint[]
  next_cursor: string | null
}

/** Every matching point. `onPage` gets all the points so far; throws if any page fails. */
export async function loadTrack(
  api: ApiClient,
  query: TrackQuery,
  signal: AbortSignal,
  onPage: (points: TrackPoint[]) => void = () => {},
): Promise<TrackPoint[]> {
  let points: TrackPoint[] = []
  let cursor: string | null = null
  do {
    const page: Page = await api.get<Page>(
      '/api/history/points',
      {
        [`${query.kind}_id`]: query.id,
        from: query.from,
        to: query.to,
        clean: query.clean,
        limit: 10_000,
        cursor,
      },
      { signal, retry: false },
    )
    points = points.concat(page.points)
    cursor = page.next_cursor
    onPage(points)
  } while (cursor)
  return points
}

/** Separate lines, split wherever the server says a segment starts. */
export function splitSegments<T extends { segment_start: boolean }>(points: T[]): T[][] {
  const lines: T[][] = []
  for (const p of points) {
    if (p.segment_start || lines.length === 0) lines.push([p])
    else lines.at(-1)!.push(p)
  }
  return lines
}
