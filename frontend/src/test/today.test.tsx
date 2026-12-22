// Stage 7 (DECISIONS C59, Stage 2 design S2, S14, S16, S19, G14): Today, the global search, Reports and Reference
// lists. Every count, website, complaint and file here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { HEALTHY, ME_ADMIN, ME_ANALYST, ME_AUDITOR, ME_REVIEWER, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const AT = '2026-12-22T06:00:00+00:00'
const VISITS = { since: AT, succeeded: 7, failed: 3, by_outcome: { page_unavailable: 2, login_required: 1 } }
const CASES = {
  view: 'cases', read_at: AT, ai: { waiting: 2 }, visits: VISITS,
  review: { to_decide: 5, to_approve: 2, returned: 1, further: 0, done: 4, all: 12,
    to_decide_by_level: { critical: 0, high: 3, medium: 1, low: 0, not_scored: 1 } },
  monitoring: { open_alerts: 3, by_level: { high: 1, medium: 2, low: 0 }, watched: 4, next_check_at: AT },
  notices: { waiting_approval: 1 },
  batches: [{ id: 7, file_name: 'SYNTHETIC_ncrp_2026-12-22.csv', state: 'completed_with_errors', rows: 40, ok: 38,
    quarantined: 1, errors: 1, uploaded_at: AT, completed_at: AT, synthetic: true }],
}
const SYSTEM = { view: 'system', read_at: AT, ai: { waiting: 0 }, visits: VISITS,
  batches: { by_state: { completed: 3, failed: 1 }, last: { state: 'completed', uploaded_at: AT } } }

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const open = (me: unknown, path: string, routes: Record<string, Reply> = {}) => {
  window.history.replaceState(null, '', path)
  serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], ...routes })
  render(<App />)
}
const link = (name: string | RegExp) => screen.getByRole('link', { name })
const at = (name: string | RegExp) => link(name).getAttribute('href')

describe('Today', () => {
  it('is the home page; every count opens its list, already filtered', async () => {
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [CASES, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Today' })).toBeTruthy()
    await screen.findByText('cases to decide')
    expect(within(screen.getByRole('navigation', { name: 'Main menu' })).getByRole('link', { name: 'Today' }).getAttribute('aria-current')).toBe('page')
    expect(at(/5\s+cases to decide/)).toBe('/queue?step=to_decide')
    // Levels with nothing to decide are left out; Not scored stays (it is not low risk).
    const levels = screen.getByRole('list', { name: 'To decide, by risk level' })
    expect(within(levels).getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
      ['High3', '/queue?step=to_decide&level=high'], ['Medium1', '/queue?step=to_decide&level=medium'],
      ['Not scored yet1', '/queue?step=to_decide&level=not_scored']])
    expect(at(/2\s+decisions wait for a Reviewer's approval/)).toBe('/queue?step=to_approve')
    expect(at(/1\s+case returned by a Reviewer/)).toBe('/queue?step=returned')
    expect(at(/0\s+cases need further examination/)).toBe('/queue?step=further')
    expect(screen.getByText('4 approved, 12 cases in all.')).toBeTruthy()
    expect(at('SYNTHETIC_ncrp_2026-12-22.csv')).toBe('/intake/7')
    expect(screen.getByText(/Done, some rows not saved · 40 rows, 38 saved · 2 rows not saved/)).toBeTruthy()
    expect(at(/3\s+alerts not yet acknowledged/)).toBe('/monitoring')
    expect(screen.getByText('(1 High, 2 Medium)')).toBeTruthy()
    expect(at(/4\s+websites watched/)).toBe('/monitoring?tab=watched')
    expect(at(/1\s+draft waits for approval by a third person/)).toBe('/notices?state=awaiting_approval')
    // Failed visits: counted, each reason opens the websites whose last visit ended that way, and Unknown is not safe.
    expect(screen.getByText('Visits that could not check the site: 3. Visits that worked: 7.')).toBeTruthy()
    expect(at('Page unavailable: 2')).toBe('/websites?visit=page_unavailable')
    expect(screen.getByText(/is Unknown, not safe/)).toBeTruthy()
    expect(screen.getByText('2 complaints wait for the local model.')).toBeTruthy()
    expect(at('Open System health')).toBe('/health')
    expect(screen.getByRole('status').textContent).toMatch(/^Counts read at /)
  })

  it('reads the counts again on request', async () => {
    let calls = 0
    open(ME_REVIEWER, '/', { 'GET /api/v1/dashboard': () => { calls += 1; return new Response(JSON.stringify(CASES), { status: 200 }) } })
    await screen.findByText('decisions wait for approval by a Reviewer who did not make them')
    expect(screen.getByRole('heading', { name: 'Needs you' })).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Read again' }))
    await waitFor(() => expect(calls).toBe(2))
  })

  it('an Auditor sees the same cards, not addressed to them, and no Intake links', async () => {
    open(ME_AUDITOR, '/', { 'GET /api/v1/dashboard': [CASES, 200] })
    expect(await screen.findByRole('heading', { name: 'Waiting for a person' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'SYNTHETIC_ncrp_2026-12-22.csv' })).toBeNull()
    expect(screen.getByText('SYNTHETIC_ncrp_2026-12-22.csv')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Open Intake' })).toBeNull()
  })

  it('the Admin sees system counts only: no case counts, no file names, no search', async () => {
    open(ME_ADMIN, '/', { 'GET /api/v1/dashboard': [SYSTEM, 200] })
    expect(await screen.findByText('Done: 3')).toBeTruthy()
    expect(screen.getByText('Stopped: 1')).toBeTruthy()
    expect(screen.getByText(/Case counts are not shown to the Admin \(decision C19\)/)).toBeTruthy()
    expect(screen.queryByRole('heading', { name: /Needs you|Waiting for a person/ })).toBeNull()
    expect(screen.queryByRole('search')).toBeNull()
    // The visit reasons are shown but do not open the website list, which the Admin may not see.
    expect(screen.getByText('Page unavailable: 2')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Page unavailable: 2' })).toBeNull()
    expect(screen.getByText('A site that could not be checked is Unknown, not safe.')).toBeTruthy()
    expect(screen.getByText('No complaint is waiting for the local model.')).toBeTruthy()
  })

  it('says so when the counts cannot be read, and never shows zeros instead', async () => {
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [{ detail: 'x' }, 500] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Today' })).toBeTruthy()
    await waitFor(() => expect(screen.queryByText('cases to decide')).toBeNull())
    expect(await screen.findByRole('button', { name: /try again/i })).toBeTruthy()
  })

  it('shows in Tamil', async () => {
    localStorage.setItem('thadam.language', 'ta')
    await i18n.changeLanguage('ta')
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [CASES, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'இன்று' })).toBeTruthy()
    expect(await screen.findByText('வழக்குகளில் முடிவு தேவை')).toBeTruthy()
  })
})

describe('search', () => {
  const HITS = {
    q: 'quick', groups: {
      complaints: { total: 1, hits: [{ ncrp_ack_no: 'SYNTHETIC-2026122201', revision_id: 31, synthetic: true }] },
      websites: { total: 7, hits: [1, 2, 3, 4, 5].map((n) => ({ id: 100 + n, type: 'domain', value: `quick${n}.test` })) },
      identifiers: { total: 1, hits: [{ id: 9, type: 'upi_vpa', value: 'quick.pay@labupi' }] },
      notices: { total: 0, hits: [] },
      campaigns: { total: 1, hits: [{ id: 3, code: 'CMP-2026-0003', status: 'open', website: 'quick1.test' }] },
    },
  }

  it('the box puts the text in the address; the results are grouped and link inside THADAM', async () => {
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [CASES, 200], 'GET /api/v1/search?q=quick': [HITS, 200] })
    const box = await screen.findByRole('searchbox', { name: 'Search THADAM' })
    await userEvent.type(box, 'q{Enter}')
    expect(window.location.pathname).toBe('/')                   // one letter is too short: nothing happens
    await userEvent.type(box, 'uick{Enter}')
    await waitFor(() => expect(window.location.pathname + window.location.search).toBe('/search?q=quick'))
    expect(await screen.findByRole('heading', { name: 'Websites (7)' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: /Draft notices/ })).toBeNull()   // empty groups are left out
    expect(at('SYNTHETIC-2026122201')).toBe('/complaints/31')
    expect(at('quick1.test')).toBe('/websites/101')
    expect(at(/UPI ID:\s*quick\.pay@labupi/)).toBe('/identifiers/9')
    expect(at('CMP-2026-0003')).toBe('/campaigns?id=3')
    expect(screen.getByText(/Showing 5 of 7\./)).toBeTruthy()
    expect(at('See all')).toBe('/websites?find=quick')
    // No link leads to a website itself.
    expect(screen.getAllByRole('link').every((a) => !(a.getAttribute('href') ?? '').includes('://'))).toBe(true)
    expect((screen.getByRole('searchbox') as HTMLInputElement).value).toBe('quick')
  })

  it('says when nothing is found', async () => {
    const none = { q: 'zz', groups: Object.fromEntries(Object.keys(HITS.groups).map((g) => [g, { total: 0, hits: [] }])) }
    open(ME_AUDITOR, '/search?q=zz', { 'GET /api/v1/search?q=zz': [none, 200] })
    expect(await screen.findByText(/^Nothing found\./)).toBeTruthy()
  })
})

describe('Reports', () => {
  const links = () => screen.getAllByRole('link').map((a) => a.getAttribute('href') ?? '')

  it('an Analyst gets the record and alert exports, not the audit log', async () => {
    open(ME_ANALYST, '/reports')
    expect(await screen.findByRole('heading', { level: 1, name: 'Reports' })).toBeTruthy()
    expect(link('All cases: CSV').getAttribute('href')).toBe('/api/v1/output-records.csv?step=all')
    expect(link('Approved cases: Excel').getAttribute('href')).toBe('/api/v1/output-records.xlsx?step=done')
    expect(link('Alerts not yet acknowledged: CSV').getAttribute('href')).toBe('/api/v1/alerts.csv?state=open')
    expect(link('All alerts: Excel').getAttribute('href')).toBe('/api/v1/alerts.xlsx')
    expect(links()).not.toContain('/api/v1/audit/events.csv')
  })

  it('the Admin gets only the audit log; an Auditor gets everything', async () => {
    open(ME_ADMIN, '/reports')
    await screen.findByRole('heading', { level: 1, name: 'Reports' })
    expect(link('Audit log: CSV').getAttribute('href')).toBe('/api/v1/audit/events.csv')
    expect(links().some((h) => h.includes('output-records') || h.includes('alerts'))).toBe(false)
    cleanup()
    open(ME_AUDITOR, '/reports')
    await screen.findByRole('heading', { level: 1, name: 'Reports' })
    expect(links()).toEqual(expect.arrayContaining(['/api/v1/audit/events.csv', '/api/v1/output-records.csv?step=all', '/api/v1/alerts.csv']))
  })
})

describe('Reference lists', () => {
  const REF = {
    website_types: [{ code: 'fake_investment_trading', label_ps: 'Fake investment/trading website', label_ta: 'போலி முதலீட்டு இணையதளம்', official: true, active: true }],
    fraud_categories: [{ code: 'online_financial_fraud', label: 'Online financial fraud', label_ta: 'இணைய நிதி மோசடி', placeholder: true }],
    fraud_types: [{ code: 'investment_scam', category: 'online_financial_fraud', label: 'Investment scam', label_ta: 'முதலீட்டு மோசடி', placeholder: true, active: true }],
    payment_modes: [{ code: 'upi', label_ps: 'UPI', label_ta: 'UPI' }],
    link_types: [{ code: 'shared_upi', strength: 'strong', description_en: 'Same UPI ID', description_ta: 'ஒரே UPI ID' }],
    status_order: [{ status: 'blacklisted', rank: 60 }, { status: 'new', rank: 10 }],
    visit_outcomes: [{ code: 'success', sort: 1 }, { code: 'page_unavailable', sort: 2 }],
    change_types: [{ code: 'payment_identifier_change', name_en: 'Payment identifier change', name_ta: 'கட்டண அடையாள மாற்றம்', level: 'high', placeholder: true }],
    brands: [{ name: 'SYNTHETIC LabBank', sector: 'bank', domains: ['labbank-official.test'], keywords: ['labbank'], synthetic: true, active: true }],
    allow_list: [],
  }

  it('shows each list read only, with PLACEHOLDER where the official list is missing', async () => {
    open(ME_REVIEWER, '/reference', { 'GET /api/v1/config/reference': [REF, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Reference lists' })).toBeTruthy()
    expect(await screen.findByText('Fake investment/trading website')).toBeTruthy()
    expect(screen.getAllByText('PLACEHOLDER - NOT THE OFFICIAL SCHEMA').length).toBe(3)
    expect(screen.getByText('Investment scam')).toBeTruthy()
    expect(screen.getByText('Strong')).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Status order' })).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Blacklisted', 'New'])
    expect(screen.getByText('labbank-official.test')).toBeTruthy()
    expect(screen.getByText('None loaded.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /save|edit|add|delete/i })).toBeNull()
  })

  it('is not for an Analyst: Today is shown and the address corrected', async () => {
    open(ME_ANALYST, '/reference', { 'GET /api/v1/dashboard': [CASES, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Today' })).toBeTruthy()
    await waitFor(() => expect(window.location.pathname).toBe('/'))
    expect(fetchMock.mock.calls.some((c) => String(c[0]).includes('/config/reference'))).toBe(false)
  })
})
