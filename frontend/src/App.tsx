// THADAM's app: who is signed in, which screen the address names, and the frame around it.
// Frontend upgrade, Stage 3 (DECISIONS C55): addresses come from one route table (src/app/routes.ts) through THADAM's
// own small router; server data for new screens goes through TanStack Query. The screens built before the upgrade
// are mounted here unchanged, at the same addresses, until each one is replaced in a later stage.
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { QueryClientProvider } from '@tanstack/react-query'
import { ROLE_REFUSED_EVENT, fetchHealth, getMe, logout, type HealthResult, type Me, type NetworkMode } from './api'
import { makeQueryClient } from './api/query'
import Shell from './app/Shell'
import { navigate, useLocation } from './app/router'
import { canOpen, href, matchRoute, routeDef, type RouteName } from './app/routes'
import SignIn, { type Notice } from './pages/SignIn'
import { ScreenBoundary } from './app/ScreenBoundary'
import { LoadingState } from './ui/States'

// Each screen is its own file, fetched the first time it is opened (Stage 8; the first load was one 794 kB file).
const HealthPage = lazy(() => import('./pages/HealthPage'))
const UsersPage = lazy(() => import('./pages/UsersPage'))
const BlacklistsPage = lazy(() => import('./pages/BlacklistsPage'))
const CampaignsPage = lazy(() => import('./pages/CampaignsPage'))
const MonitoringPage = lazy(() => import('./pages/MonitoringPage'))
const VerifyPage = lazy(() => import('./pages/VerifyPage'))
const RulesPage = lazy(() => import('./pages/RulesPage'))
const NoticesPage = lazy(() => import('./pages/NoticesPage'))
const AuditPage = lazy(() => import('./pages/AuditPage'))
const ComplaintsPage = lazy(() => import('./pages/ComplaintsPage'))
const ApprovalsPage = lazy(() => import('./pages/ApprovalsPage'))
const IntakePage = lazy(() => import('./pages/IntakePage'))
const BatchPage = lazy(() => import('./pages/BatchPage'))
const ComplaintPage = lazy(() => import('./pages/ComplaintPage'))
const WebsitesPage = lazy(() => import('./pages/WebsitesPage'))
const WebsitePage = lazy(() => import('./pages/WebsitePage'))
const QueuePage = lazy(() => import('./pages/QueuePage'))
const CasePage = lazy(() => import('./pages/CasePage'))
const EvidencePage = lazy(() => import('./pages/EvidencePage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const ReportsPage = lazy(() => import('./pages/ReportsPage'))
const ReferencePage = lazy(() => import('./pages/ReferencePage'))
const SearchPage = lazy(() => import('./pages/SearchPage'))
const IdentifiersPage = lazy(() => import('./pages/IdentifiersPage'))
const IdentifierPage = lazy(() => import('./pages/IdentifiersPage').then((m) => ({ default: m.IdentifierPage })))

interface HealthState {
  loading: boolean
  result: HealthResult | null
}

type Auth = { kind: 'checking' } | { kind: 'out'; notice: Notice } | { kind: 'in'; me: Me }

export default function App() {
  const { t } = useTranslation()
  const [health, setHealth] = useState<HealthState>({ loading: true, result: null })
  const [auth, setAuth] = useState<Auth>({ kind: 'checking' })
  const { pathname, search } = useLocation()
  // The last queue list the officer looked at (its tab and filters), so a case can step through it and Back returns to it.
  const [lastQueue, setLastQueue] = useState<string | null>(null)

  // Set when the browser turned out to be signed in as another account (another tab); cleared on sign-in or sign-out.
  const [changedTo, setChangedTo] = useState<Me | null>(null)
  const authRef = useRef(auth)
  authRef.current = auth

  const sessionEnded = useCallback(() => {
    setChangedTo(null)
    setAuth({ kind: 'out', notice: 'session_ended' })
  }, [])
  // One store of server answers per app; a signed-out answer from any new screen ends the session once.
  const [queryClient] = useState(() => makeQueryClient(sessionEnded))

  // Nothing one officer saw stays in memory for the next person at this computer.
  useEffect(() => {
    if (auth.kind === 'out') queryClient.clear()
  }, [auth.kind, queryClient])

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
    queryClient.clear() // lab data appears or disappears with the mode: nothing read before the switch is shown again
  }, [queryClient])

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
      if (r.kind === 'out') return sessionEnded()
      if (r.kind === 'in' && (r.me.id !== before.me.id || r.me.role !== before.me.role)) {
        queryClient.clear() // what the other account saw does not stay for this one
        setLastQueue(null)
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
  }, [queryClient, sessionEnded])

  const signOut = useCallback(async () => {
    await logout()
    setChangedTo(null)
    setAuth({ kind: 'out', notice: null })
  }, [])

  const networkMode = health.result?.kind === 'answer' ? health.result.body.network_mode : null
  const me = auth.kind === 'in' ? auth.me : null

  // An address THADAM does not have shows the Dashboard. A screen this role may not open (for
  // example /users typed by an Analyst) shows the Dashboard too, and the address is corrected. The server refuses the data
  // either way.
  const hit = matchRoute(pathname)
  const asked: RouteName = hit?.route.name ?? 'today'
  const shown: RouteName = me && canOpen(me.role, asked) ? asked : 'today'
  useEffect(() => {
    if (me && shown !== asked) navigate(routeDef(shown).path, { replace: true })
  }, [me, shown, asked])

  const caseId = shown === 'case' && hit ? Number(hit.params.id) : null
  const paramId = hit && shown === asked && hit.params.id ? Number(hit.params.id) : null
  const openCase = useCallback((id: number) => navigate(href('case', { id })), [])
  const queueQuery = search.toString()
  useEffect(() => {
    if (shown === 'queue') setLastQueue(queueQuery)
  }, [shown, queueQuery])

  return (
    <QueryClientProvider client={queryClient}>
      <Shell networkMode={networkMode} me={me} current={shown} onSignOut={() => void signOut()}>
        {auth.kind === 'checking' && null}
        {auth.kind === 'out' && <SignIn notice={auth.notice} onSignedIn={(signedIn) => { setChangedTo(null); setAuth({ kind: 'in', me: signedIn }) }} />}
        {me && changedTo && changedTo.id === me.id && (
          <p className="warn" role="alert">
            {t('auth.account_changed', { name: changedTo.display_name, role: t(`roles.${changedTo.role}`) })}
          </p>
        )}
        {me && (
          <ScreenBoundary key={`${me.id} ${me.role} ${shown}`}>
            <Suspense fallback={<LoadingState lines={4} />}>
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
              {me && shown === 'complaints' && <ComplaintsPage me={me} />}
              {me && shown === 'intake' && <IntakePage onSessionEnded={sessionEnded} />}
              {me && shown === 'intake_batch' && paramId !== null && <BatchPage key={paramId} id={paramId} onSessionEnded={sessionEnded} />}
              {me && shown === 'complaint' && paramId !== null && <ComplaintPage key={paramId} id={paramId} me={me} onSessionEnded={sessionEnded} />}
              {me && shown === 'websites' && <WebsitesPage />}
              {me && shown === 'website' && paramId !== null && <WebsitePage key={paramId} id={paramId} me={me} onSessionEnded={sessionEnded} />}
              {me && shown === 'identifiers' && <IdentifiersPage />}
              {me && shown === 'identifier' && paramId !== null && <IdentifierPage key={paramId} id={paramId} />}
              {me && shown === 'approvals' && <ApprovalsPage me={me} onSessionEnded={sessionEnded} />}
              {me && shown === 'queue' && <QueuePage />}
              {me && shown === 'case' && caseId !== null && (
                <CasePage key={caseId} id={caseId} me={me} queueSearch={lastQueue} onQueueSearch={setLastQueue}
                  onBack={() => navigate(href('queue') + (lastQueue ? `?${lastQueue}` : ''))} onSessionEnded={sessionEnded} />
              )}
              {me && shown === 'evidence' && <EvidencePage me={me} />}
              {me && shown === 'today' && <DashboardPage me={me} health={health.result} healthLoading={health.loading} />}
              {me && shown === 'search' && <SearchPage />}
              {me && shown === 'reports' && <ReportsPage me={me} />}
              {me && shown === 'reference' && <ReferencePage />}
            </Suspense>
          </ScreenBoundary>
        )}
      </Shell>
    </QueryClientProvider>
  )
}
