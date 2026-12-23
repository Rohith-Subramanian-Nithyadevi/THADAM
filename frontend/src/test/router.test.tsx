// Frontend upgrade, Stage 3: the own router, the route table and the menu (DECISIONS C55 f, g; redesign 22 Dec).
import type React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import type { Role } from '../api'
import { Link, build, navigate, setSearch, useLocation } from '../app/router'
import { ROUTES, canOpen, href, matchRoute, menuFor, settingsFor, type RouteName } from '../app/routes'
import { HEALTHY, ME_ADMIN, ME_ANALYST, ME_AUDITOR, serve } from './fixtures'

const fetchMock = vi.fn()

beforeEach(async () => {
  window.history.replaceState(null, '', '/')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('route table', () => {
  it('finds each address, with the record number as a parameter', () => {
    expect(matchRoute('/')?.route.name).toBe('today')
    expect(matchRoute('/health')?.route.name).toBe('health')
    expect(matchRoute('/complaints')?.route.name).toBe('complaints')
    expect(matchRoute('/complaints/')?.route.name).toBe('complaints')
    expect(matchRoute('/case/12')).toEqual({ route: expect.objectContaining({ name: 'case' }), params: { id: '12' } })
    expect(matchRoute('/intake/7')).toEqual({ route: expect.objectContaining({ name: 'intake_batch' }), params: { id: '7' } })
    expect(matchRoute('/complaints/1002')?.route.name).toBe('complaint')
  })

  it('does not match addresses THADAM does not have, or numbers that are not record numbers', () => {
    for (const p of ['/nope', '/case', '/case/abc', '/case/-1', '/case/1234567890123456', '/case/1/x', '/queue', '/complaints.html', '/COMPLAINTS']) {
      expect(matchRoute(p), p).toBeNull()
    }
  })

  it('builds addresses and refuses a missing parameter', () => {
    expect(href('case', { id: 12 })).toBe('/case/12')
    expect(href('health')).toBe('/health')
    expect(href('today')).toBe('/')
    expect(() => build('/case/:id', {})).toThrow()
  })

  // The same table as the screen check before the upgrade (App.tsx allowed(), F02-F29): nothing opens up.
  it('lets each role open exactly the screens it could open before the upgrade', () => {
    const before: Record<RouteName, Role[]> = {
      health: ['analyst', 'reviewer', 'auditor', 'admin'],
      // Redesign part 2: one list of complaints, for the readers of case data; uploading stays with officers.
      complaints: ['analyst', 'reviewer', 'auditor'], intake: ['analyst', 'reviewer'],
      // Redesign part 3: what waits for a second officer; the server lets only a Reviewer approve.
      approvals: ['reviewer'],
      case: ['analyst', 'reviewer', 'auditor'],
      campaigns: ['analyst', 'reviewer', 'auditor'], monitoring: ['analyst', 'reviewer', 'auditor'],
      verify: ['analyst', 'reviewer', 'auditor'], notices: ['analyst', 'reviewer', 'auditor'],
      rules: ['reviewer', 'auditor', 'admin'], audit: ['auditor', 'admin'],
      users: ['admin'], blacklists: ['admin'],
      // Stage 4 (C56), new screens: a file's page as Intake; a complaint's facts and identifiers also for Auditors,
      // whose server routes already allowed them (the text, suspect details and AI reading stay officer-only).
      intake_batch: ['analyst', 'reviewer'], complaint: ['analyst', 'reviewer', 'auditor'],
      // Stage 5 (C57), new read-only screens for the same readers as the case view and campaigns.
      websites: ['analyst', 'reviewer', 'auditor'], website: ['analyst', 'reviewer', 'auditor'],
      identifiers: ['analyst', 'reviewer', 'auditor'], identifier: ['analyst', 'reviewer', 'auditor'],
      // Stage 6 (C58): every sealed bundle, for the readers who could already open each one from its case. Not Admin (C19).
      evidence: ['analyst', 'reviewer', 'auditor'],
      // Stage 7 (C59): Today for everyone (the Admin sees system counts only), search for the readers of case data,
      // Reports for everyone (each role sees only its own exports), Reference lists as the server's B9 roles.
      today: ['analyst', 'reviewer', 'auditor', 'admin'], search: ['analyst', 'reviewer', 'auditor'],
      reports: ['analyst', 'reviewer', 'auditor', 'admin'], reference: ['reviewer', 'auditor', 'admin'],
    }
    expect(ROUTES.map((r) => r.name).sort()).toEqual(Object.keys(before).sort())
    for (const role of ['analyst', 'reviewer', 'auditor', 'admin'] as Role[]) {
      for (const r of ROUTES) expect(canOpen(role, r.name), `${role} ${r.name}`).toBe(before[r.name].includes(role))
    }
  })

  it('builds one plain menu in the order of the work, only with what the role may open', () => {
    const names = (role: Role) => menuFor(role).map((r) => r.name)
    const cases = ['websites', 'identifiers', 'campaigns', 'monitoring', 'notices', 'evidence', 'reports']
    expect(names('analyst')).toEqual(['today', 'complaints', ...cases, 'health'])
    expect(names('reviewer')).toEqual(['today', 'complaints', 'approvals', ...cases, 'health'])
    expect(names('auditor')).toEqual(['today', 'complaints', ...cases, 'audit', 'health'])
    expect(names('admin')).toEqual(['today', 'reports', 'audit', 'users', 'health'])
  })

  it('every screen is in the menu, under a menu item or inside Settings, for each role that may open it', () => {
    for (const role of ['analyst', 'reviewer', 'auditor', 'admin'] as Role[]) {
      expect(settingsFor(role, 'health')).toEqual(['health', 'rules', 'reference', 'blacklists'].filter((n) => canOpen(role, n as RouteName)))
    }
    for (const r of ROUTES) expect(Boolean(r.menu) || Boolean(r.under), r.name).toBe(true)
    expect(settingsFor('admin', 'users')).toEqual([])
  })
})

function Where() {
  const { pathname, search } = useLocation()
  return <p data-testid="where">{pathname}|{search.toString()}</p>
}

describe('router', () => {
  it('re-renders on navigate and on Back', async () => {
    render(<Where />)
    expect(screen.getByTestId('where').textContent).toBe('/|')
    act(() => navigate('/complaints?level=high'))
    expect(screen.getByTestId('where').textContent).toBe('/complaints|level=high')
    act(() => window.history.back())
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/|'))
  })

  it('setSearch changes the query string in place: no extra Back steps, empty values removed', () => {
    window.history.replaceState(null, '', '/complaints?level=high&find=x')
    render(<Where />)
    const steps = window.history.length
    act(() => setSearch({ find: 'abc' }))
    act(() => setSearch({ find: 'abcd', level: null }))
    expect(screen.getByTestId('where').textContent).toBe('/complaints|find=abcd')
    expect(window.history.length).toBe(steps)
  })

  it('setSearch with push adds one Back step', async () => {
    window.history.replaceState(null, '', '/complaints?find=abcd')
    render(<Where />)
    act(() => setSearch({ find: '' }, { push: true }))
    expect(screen.getByTestId('where').textContent).toBe('/complaints|')
    act(() => window.history.back())
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/complaints|find=abcd'))
  })

  it('a link is a real link; a plain click stays in the page, Ctrl+click is left to the browser', async () => {
    // The wrapper records whether the link kept the click for itself, then stops jsdom's own page load.
    const kept: boolean[] = []
    const stop = (e: React.MouseEvent) => { kept.push(e.defaultPrevented); e.preventDefault() }
    render(<div onClick={stop}><Link to="/campaigns">Campaigns</Link><Where /></div>)
    const a = screen.getByRole('link', { name: 'Campaigns' })
    expect(a.getAttribute('href')).toBe('/campaigns')
    await userEvent.click(a)
    expect(screen.getByTestId('where').textContent).toBe('/campaigns|')
    act(() => navigate('/'))
    const user = userEvent.setup()
    await user.keyboard('{Control>}')
    await user.click(a)
    await user.keyboard('{/Control}')
    expect(screen.getByTestId('where').textContent).toBe('/|')
    expect(kept).toEqual([true, false])
  })
})

describe('new shell', () => {
  const open = (me: unknown, path = '/') => {
    window.history.replaceState(null, '', path)
    serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200] })
    render(<App />)
  }

  it('has no group labels, and marks the list while a case is open', async () => {
    open(ME_AUDITOR, '/case/5')
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getAllByRole('link').map((a) => a.textContent)).toEqual(['Dashboard', 'Complaints', 'Websites', 'Scam details',
      'Linked scams', 'Watchlist', 'Notices', 'Evidence', 'Reports', 'Activity log', 'Settings'])
    expect(within(nav).getByRole('link', { name: 'Complaints' }).getAttribute('aria-current')).toBe('page')
  })

  it('the folded menu opens and closes with its button, and closes after a choice', async () => {
    open(ME_ANALYST)
    const btn = await screen.findByRole('button', { name: 'Menu' })
    expect(btn.getAttribute('aria-expanded')).toBe('false')
    await userEvent.click(btn)
    expect(btn.getAttribute('aria-expanded')).toBe('true')
    await userEvent.click(screen.getByRole('link', { name: 'Reports' }))
    await waitFor(() => expect(btn.getAttribute('aria-expanded')).toBe('false'))
  })

  it('has a skip link to the work area as the first stop for the keyboard', async () => {
    open(ME_ANALYST)
    await screen.findByRole('heading', { level: 1, name: 'Dashboard' })
    await userEvent.tab()
    const skip = screen.getByRole('link', { name: 'Skip to the work area' })
    expect(document.activeElement).toBe(skip)
    expect(skip.getAttribute('href')).toBe('#work')
    expect(document.getElementById('work')?.tagName).toBe('MAIN')
  })

  it('after a menu choice the keyboard lands in the work area, not back in the menu', async () => {
    open(ME_ADMIN)
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    within(nav).getByRole('link', { name: 'Activity log' }).focus()
    await userEvent.keyboard('{Enter}')
    expect(window.location.pathname).toBe('/audit')
    await waitFor(() => expect(document.activeElement?.id).toBe('work'))
  })

  it('an unknown address shows the Dashboard and leaves the address alone; a forbidden one is corrected', async () => {
    open(ME_ANALYST, '/no-such-screen')
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(window.location.pathname).toBe('/no-such-screen')
    cleanup()
    open(ME_ANALYST, '/audit')
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    await waitFor(() => expect(window.location.pathname).toBe('/'))
    expect(fetchMock.mock.calls.some((c) => String(c[0]).startsWith('/api/v1/audit'))).toBe(false)
  })
})
