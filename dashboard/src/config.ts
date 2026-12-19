/** The backend's address. Public; set VITE_API_BASE_URL to use another one. */
export const API_BASE: string = (
  import.meta.env.VITE_API_BASE_URL || 'https://farmtwin.onrender.com'
).replace(/\/+$/, '')

/** OpenStreetMap-based background, the same one the phone uses. One constant, replaceable. */
export const STYLE_URL = 'https://tiles.openfreemap.org/styles/liberty'

/** The server's default segment gap. Live points carry no segment_start (design D6). */
export const LIVE_GAP_MS = 120_000
export const TRAIL_MS = 60 * 60_000
/** A position older than this is shown as "last seen", not live. */
export const LIVE_AGE_MS = 120_000
export const HIDDEN_PAUSE_MS = 5 * 60_000
