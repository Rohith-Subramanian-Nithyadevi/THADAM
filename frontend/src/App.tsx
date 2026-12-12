import { useCallback, useEffect, useState } from 'react'
import { fetchHealth, getMe, logout, type HealthResult, type Me } from './api'
import Shell, { type Page } from './components/Shell'
import HealthPage from './pages/HealthPage'
import SignIn, { type Notice } from './pages/SignIn'
import UsersPage from './pages/UsersPage'
import IntakePage from './pages/IntakePage'

interface HealthState {
  loading: boolean
  result: HealthResult | null
}

type Auth = { kind: 'checking' } | { kind: 'out'; notice: Notice } | { kind: 'in'; me: Me }

const PATHS: Record<Page, string> = { health: '/', users: '/users', intake: '/intake' }

function pageFromPath(): Page {
  const path = window.location.pathname.replace(/\/+$/, '')
  return path === '/users' ? 'users' : path === '/intake' ? 'intake' : 'health'
}

// Screens an account may open (no menu item, and no screen, for what the role may not use).
function allowed(me: Me, page: Page): boolean {
  return page === 'health' || (page === 'users' && me.role === 'admin') ||
    (page === 'intake' && (me.role === 'analyst' || me.role === 'reviewer'))
}

export default function App() {
  const [health, setHealth] = useState<HealthState>({ loading: true, result: null })
  const [auth, setAuth] = useState<Auth>({ kind: 'checking' })
  const [page, setPage] = useState<Page>(pageFromPath)

  // Checks only on open and when the officer presses Check again (no automatic polling).
  // While checking, the old answer is hidden so it is never mistaken for the current state.
  const check = useCallback(async () => {
    setHealth({ loading: true, result: null })
    const result = await fetchHealth()
    setHealth({ loading: false, result })
  }, [])

  useEffect(() => {
    void check()
    void getMe().then((r) =>
      setAuth(r.kind === 'in' ? r : { kind: 'out', notice: r.kind === 'unreachable' ? 'unreachable' : null }),
    )
  }, [check])

  useEffect(() => {
    const onPop = () => setPage(pageFromPath())
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const navigate = useCallback((to: Page) => {
    if (window.location.pathname !== PATHS[to]) window.history.pushState(null, '', PATHS[to])
    setPage(to)
  }, [])

  const sessionEnded = useCallback(() => setAuth({ kind: 'out', notice: 'session_ended' }), [])

  const signOut = useCallback(async () => {
    await logout()
    setAuth({ kind: 'out', notice: null })
  }, [])

  const networkMode = health.result?.kind === 'answer' ? health.result.body.network_mode : null
  const me = auth.kind === 'in' ? auth.me : null
  const shown: Page = me && allowed(me, page) ? page : 'health'

  // A screen this role may not open (for example /users typed by an Analyst) is replaced by System health.
  useEffect(() => {
    if (me && shown !== page) {
      window.history.replaceState(null, '', PATHS[shown])
      setPage(shown)
    }
  }, [me, shown, page])

  return (
    <Shell networkMode={networkMode} me={me} page={shown} onNavigate={navigate} onSignOut={() => void signOut()}>
      {auth.kind === 'checking' && null}
      {auth.kind === 'out' && <SignIn notice={auth.notice} onSignedIn={(signedIn) => setAuth({ kind: 'in', me: signedIn })} />}
      {me && shown === 'health' && (
        <HealthPage loading={health.loading} result={health.result} onCheck={() => void check()} />
      )}
      {me && shown === 'users' && <UsersPage me={me} onSessionEnded={sessionEnded} />}
      {me && shown === 'intake' && <IntakePage onSessionEnded={sessionEnded} />}
    </Shell>
  )
}
