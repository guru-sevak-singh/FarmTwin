import { useEffect, useMemo, useState } from 'react'
import { ApiClient } from '../api/client'
import { GIVE_UP_MS, ServerMonitor } from '../api/server'
import { clearToken, loadToken, saveToken } from '../api/token'
import { API_BASE } from '../config'
import { Dashboard } from './Dashboard'
import { SignIn } from './SignIn'
import { useNow, usePaused, useStore } from './hooks'

export function App() {
  const [server] = useState(() => new ServerMonitor(API_BASE))
  const [token, setToken] = useState(loadToken)
  const [reason, setReason] = useState<string | null>(null)
  const paused = usePaused()

  useEffect(() => {
    if (!paused) return
    server.pause()
    return () => server.resume()
  }, [paused, server])

  const session = useMemo(() => {
    if (!token) return null
    const signOut = (why: string | null) => {
      clearToken()
      setToken(null)
      setReason(why)
    }
    const refused = 'The server no longer accepts this token. Enter the new one.'
    return {
      api: new ApiClient(API_BASE, token, server, () => signOut(refused)),
      signOut: () => signOut(null),
    }
  }, [token, server])

  return (
    <>
      <ServerNotice server={server} />
      {session ? (
        <Dashboard
          key={token}
          api={session.api}
          server={server}
          paused={paused}
          onSignOut={session.signOut}
        />
      ) : (
        <SignIn
          server={server}
          reason={reason}
          onAccepted={(accepted, remember) => {
            saveToken(accepted, remember)
            setReason(null)
            setToken(accepted)
          }}
        />
      )}
    </>
  )
}

function ServerNotice({ server }: { server: ServerMonitor }) {
  const state = useStore(server.state)
  return state.kind === 'waiting' ? <Waiting since={state.since} /> : null
}

function Waiting({ since }: { since: number }) {
  const seconds = Math.max(0, Math.round((useNow(1000) - since) / 1000))
  return (
    <div className="server-notice" role="status">
      {seconds * 1000 < GIVE_UP_MS ? (
        <>
          <strong>The server is waking up.</strong> This can take about a minute. Waited {seconds} s.
        </>
      ) : (
        <>
          <strong>The server cannot be reached.</strong> Still trying, for{' '}
          {Math.floor(seconds / 60)} min now. Check your internet connection.
        </>
      )}
    </div>
  )
}
