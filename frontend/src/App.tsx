import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ROLE_REFUSED_EVENT, fetchHealth, getMe, logout, type HealthResult, type Me, type NetworkMode } from './api'
import Shell, { type Page } from './components/Shell'
import HealthPage from './pages/HealthPage'
import SignIn, { type Notice } from './pages/SignIn'
import UsersPage from './pages/UsersPage'
import BlacklistsPage from './pages/BlacklistsPage'
import CampaignsPage from './pages/CampaignsPage'
import MonitoringPage from './pages/MonitoringPage'
import VerifyPage from './pages/VerifyPage'
import RulesPage from './pages/RulesPage'
import NoticesPage from './pages/NoticesPage'
import AuditPage from './pages/AuditPage'
import IntakePage from './pages/IntakePage'
import QueuePage, { START } from './pages/QueuePage'
import CasePage from './pages/CasePage'
import type { QueueFilter } from './cases'

interface HealthState {
  loading: boolean
  result: HealthResult | null
}

type Auth = { kind: 'checking' } | { kind: 'out'; notice: Notice } | { kind: 'in'; me: Me }

const PATHS: Record<Exclude<Page, 'case'>, string> = { health: '/', users: '/users', intake: '/intake', queue: '/queue', blacklists: '/blacklists', campaigns: '/campaigns', monitoring: '/monitoring', verify: '/verify', rules: '/rules', notices: '/notices', audit: '/audit' }

// /case/12 is the case view of record 12.
function caseFromPath(): number | null {
  const m = /^\/case\/(\d{1,15})\/*$/.exec(window.location.pathname)
  return m ? Number(m[1]) : null
}

function pageFromPath(): Page {
  const path = window.location.pathname.replace(/\/+$/, '')
  if (caseFromPath() !== null) return 'case'
  const found = (Object.keys(PATHS) as (keyof typeof PATHS)[]).find((p) => PATHS[p] === path)
  return found ?? 'health'
}

// Screens an account may open (no menu item, and no screen, for what the role may not use).
function allowed(me: Me, page: Page): boolean {
  return page === 'health' || (page === 'audit' && (me.role === 'auditor' || me.role === 'admin')) || (page === 'notices' && me.role !== 'admin') || (page === 'rules' && me.role !== 'analyst') || ((page === 'users' || page === 'blacklists') && me.role === 'admin') ||
    (page === 'intake' && (me.role === 'analyst' || me.role === 'reviewer')) ||
    ((page === 'queue' || page === 'case' || page === 'campaigns' || page === 'monitoring' || page === 'verify') && me.role !== 'admin')
}

export default function App() {
  const { t } = useTranslation()
  const [health, setHealth] = useState<HealthState>({ loading: true, result: null })
  const [auth, setAuth] = useState<Auth>({ kind: 'checking' })
  // Set when the browser turned out to be signed in as another account (another tab); cleared on sign-in or sign-out.
  const [changedTo, setChangedTo] = useState<Me | null>(null)
  const authRef = useRef(auth)
  authRef.current = auth
  const [page, setPage] = useState<Page>(pageFromPath)
  const [caseId, setCaseId] = useState<number | null>(caseFromPath)
  const [filter, setFilter] = useState<QueueFilter>(START)

  // Checks only on open and when the officer presses Check again (no automatic polling).
  // While checking, the old answer is hidden so it is never mistaken for the current state.
  const check = useCallback(async () => {
    setHealth({ loading: true, result: null })
    const result = await fetchHealth()
    setHealth({ loading: false, result })
  }, [])

  // The switch answers with the mode that now counts; the other parts of the last check stay as they are.
  const switched = useCallback((mode: NetworkMode) => {
    setHealth((h) => (h.result?.kind === 'answer' ? { ...h, result: { kind: 'answer', body: { ...h.result.body, network_mode: mode } } } : h))
  }, [])

  useEffect(() => {
    void check()
    void getMe().then((r) =>
      setAuth(r.kind === 'in' ? r : { kind: 'out', notice: r.kind === 'unreachable' ? 'unreachable' : null }),
    )
  }, [check])

  // All tabs share one sign-in cookie. On a role refusal (403) and when the officer comes back to this tab, ask who is
  // signed in now. Another account: show its screens with a notice. Nobody: back to sign in. Same account: nothing.
  useEffect(() => {
    let busy = false
    const recheck = async () => {
      const before = authRef.current
      if (busy || before.kind !== 'in' || document.visibilityState === 'hidden') return
      busy = true
      const r = await getMe()
      busy = false
      if (authRef.current !== before) return
      if (r.kind === 'out') return setAuth({ kind: 'out', notice: 'session_ended' })
      if (r.kind === 'in' && (r.me.id !== before.me.id || r.me.role !== before.me.role)) {
        setChangedTo(r.me)
        setAuth({ kind: 'in', me: r.me })
      }
    }
    const onRefused = () => void recheck()
    window.addEventListener(ROLE_REFUSED_EVENT, onRefused)
    document.addEventListener('visibilitychange', onRefused)
    return () => {
      window.removeEventListener(ROLE_REFUSED_EVENT, onRefused)
      document.removeEventListener('visibilitychange', onRefused)
    }
  }, [])

  useEffect(() => {
    const onPop = () => {
      setPage(pageFromPath())
      setCaseId(caseFromPath())
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const navigate = useCallback((to: Page) => {
    if (to === 'case') return // a case is opened with its number, see openCase
    if (window.location.pathname !== PATHS[to]) window.history.pushState(null, '', PATHS[to])
    setPage(to)
  }, [])

  const openCase = useCallback((id: number) => {
    window.history.pushState(null, '', `/case/${id}`)
    setCaseId(id)
    setPage('case')
  }, [])

  const sessionEnded = useCallback(() => {
    setChangedTo(null)
    setAuth({ kind: 'out', notice: 'session_ended' })
  }, [])

  const signOut = useCallback(async () => {
    await logout()
    setChangedTo(null)
    setAuth({ kind: 'out', notice: null })
  }, [])

  const networkMode = health.result?.kind === 'answer' ? health.result.body.network_mode : null
  const me = auth.kind === 'in' ? auth.me : null
  const shown: Page = me && allowed(me, page) ? page : 'health'

  // A screen this role may not open (for example /users typed by an Analyst) is replaced by System health.
  useEffect(() => {
    if (me && shown !== page && shown !== 'case') {
      window.history.replaceState(null, '', PATHS[shown])
      setPage(shown)
    }
  }, [me, shown, page])

  return (
    <Shell networkMode={networkMode} me={me} page={shown} onNavigate={navigate} onSignOut={() => void signOut()}>
      {auth.kind === 'checking' && null}
      {auth.kind === 'out' && <SignIn notice={auth.notice} onSignedIn={(signedIn) => { setChangedTo(null); setAuth({ kind: 'in', me: signedIn }) }} />}
      {me && changedTo && changedTo.id === me.id && (
        <p className="warn" role="alert">
          {t('auth.account_changed', { name: changedTo.display_name, role: t(`roles.${changedTo.role}`) })}
        </p>
      )}
      {me && shown === 'health' && (
        <HealthPage me={me} loading={health.loading} result={health.result} onCheck={() => void check()}
          onSwitched={switched} onSessionEnded={sessionEnded} />
      )}
      {me && shown === 'users' && <UsersPage me={me} onSessionEnded={sessionEnded} />}
      {me && shown === 'blacklists' && <BlacklistsPage onSessionEnded={sessionEnded} />}
      {me && shown === 'campaigns' && <CampaignsPage me={me} onSessionEnded={sessionEnded} />}
      {me && shown === 'notices' && <NoticesPage onOpenCase={openCase} onSessionEnded={sessionEnded} />}
      {me && shown === 'audit' && <AuditPage onSessionEnded={sessionEnded} />}
      {me && shown === 'rules' && <RulesPage me={me} onSessionEnded={sessionEnded} />}
      {me && shown === 'verify' && <VerifyPage onSessionEnded={sessionEnded} />}
      {me && shown === 'monitoring' && <MonitoringPage me={me} onSessionEnded={sessionEnded} />}
      {me && shown === 'intake' && <IntakePage onSessionEnded={sessionEnded} />}
      {me && shown === 'queue' && (
        <QueuePage filter={filter} onFilter={setFilter} onOpen={openCase} onSessionEnded={sessionEnded} />
      )}
      {me && shown === 'case' && caseId !== null && (
        <CasePage key={caseId} id={caseId} me={me} onBack={() => navigate('queue')} onSessionEnded={sessionEnded} />
      )}
    </Shell>
  )
}
