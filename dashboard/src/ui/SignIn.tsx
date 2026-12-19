import { type FormEvent, useEffect, useRef, useState } from 'react'
import { ApiClient, ApiError } from '../api/client'
import type { ServerMonitor } from '../api/server'
import { API_BASE } from '../config'

interface Props {
  server: ServerMonitor
  reason: string | null
  onAccepted: (token: string, remember: boolean) => void
}

export function SignIn({ server, reason, onAccepted }: Props) {
  const [value, setValue] = useState('')
  const [remember, setRemember] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState(reason)
  const stop = useRef<AbortController | null>(null)

  useEffect(() => {
    void server.ensureUp() // wake the server while the token is being typed
    return () => stop.current?.abort()
  }, [server])

  async function submit(e: FormEvent) {
    e.preventDefault()
    const token = value.trim()
    // Anything else can't be sent in a header, and would look like a network fault.
    if (!/^[\x21-\x7e]+$/.test(token)) return setProblem('That token was not accepted.')
    setBusy(true)
    setProblem(null)
    stop.current = new AbortController()
    const { signal } = stop.current
    try {
      await new ApiClient(API_BASE, token, server).get('/api/farm', {}, { signal })
    } catch (error) {
      if (signal.aborted) return
      // 404: no farm yet, but the token was right.
      if (!(error instanceof ApiError && error.status === 404)) {
        setBusy(false)
        const refused = error instanceof ApiError && error.status === 401
        return setProblem(refused ? 'That token was not accepted.' : (error as Error).message)
      }
    }
    onAccepted(token, remember)
  }

  return (
    <main className="sign-in">
      <form onSubmit={(e) => void submit(e)}>
        <h1>FarmTwin</h1>
        <label htmlFor="token">Admin token</label>
        <input
          id="token"
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="fta_…"
          disabled={busy}
          required
        />
        <label className="check">
          <input
            type="checkbox"
            checked={remember}
            onChange={(e) => setRemember(e.target.checked)}
            disabled={busy}
          />
          Remember on this computer
        </label>
        <p className="hint">
          This token can also change farm data. Don’t let a shared computer remember it.
        </p>
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? 'Checking…' : 'Open the farm'}
        </button>
      </form>
    </main>
  )
}
