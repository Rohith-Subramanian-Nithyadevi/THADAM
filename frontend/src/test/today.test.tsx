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
const C = { record_id: 41, revision_id: 9, ack_no: 'SYNTHETIC-1', category: 'Online Financial Fraud', sub_category: 'Investment', amount: '210000.00',
  complaint_at: '2026-12-21T12:00:00+00:00', incident_at: '2026-12-21T06:00:00+00:00', district: 'Salem', website: 'trade.test', level: 'high', returned: true }
const ANALYST = { ...CASES, desk: { complaints: 2, returned: 1, further: 0, shared: { type: 'bank_account', others: 4 },
  next: [C, { ...C, record_id: 42, ack_no: 'SYNTHETIC-2', amount: null, sub_category: 'Job fraud', website: 'jobs.test', level: null, returned: false }] } }
const REVIEWER = { ...CASES, desk: { can_approve: 1, own_waiting: 1, high: 3, rule_drafts: 2, growing: [{ id: 3, code: 'CMP-2026-0003', added: 2, websites: 6 }],
  approvals: [{ record_id: 51, revision_id: 12, website: 'loan.test', decided_by: 'SYNTHETIC Analyst One', state: 'benign_false_positive', type_ps: null, type_ta: null, decided_at: AT, level: 'high' }] } }
const AUDITOR = { ...CASES, desk: { chain: { at: AT, valid: true, checked: 1762 }, week: { decisions: 6, approvals: 4, text_opened: 9, refused: 2, failed_sign_ins: 0 },
  most_opened: { name: 'SYNTHETIC Analyst One', count: 7 }, bundles: [{ id: 1, record_id: 51, created_at: AT, website: 'loan.test' }] } }
const SYSTEM = { view: 'system', read_at: AT, ai: { waiting: 0 }, visits: VISITS,
  batches: { by_state: { completed: 3, failed: 1 }, last: { state: 'completed', uploaded_at: AT } },
  desk: { accounts: { locked: 1, not_set_up: 2 }, mode_since: null } }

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

describe('Dashboard', () => {
  it('an Analyst starts with the most urgent complaint; every number opens its list', async () => {
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [ANALYST, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(await screen.findByRole('heading', { name: '₹ 2,10,000 lost on trade.test' })).toBeTruthy()
    expect(screen.getByText('2 complaints are waiting for your decision.')).toBeTruthy()
    expect(screen.getByText('The Bank account in it is also in 4 other complaints.')).toBeTruthy()
    expect(screen.getByText('Filed within a day of the loss.')).toBeTruthy()
    expect(at('Open and decide')).toBe('/complaints/9')
    expect(at(/^2\s+Complaints to decide/)).toBe('/complaints?show=to_decide')
    expect(at(/^1\s+Sent back by a Reviewer/)).toBe('/complaints?show=returned')
    expect(at(/^0\s+Need more checking/)).toBe('/complaints?show=further')
    expect(at(/^2\s+Rows to correct/)).toBe('/intake/7?tab=rows')
    // The next complaint: a missing amount and a missing score are said in words, never as 0 or low.
    const next = within(screen.getByRole('list', { name: 'Next complaints' })).getByRole('link')
    expect(next.getAttribute('href')).toBe('/complaints/9')
    expect(next.textContent).toMatch(/Job fraud.*Loss not given.*jobs\.test.*Not scored yet/)
    expect(screen.getByText('Done, some rows not saved. 38 of 40 complaints accepted')).toBeTruthy()
    expect(screen.getByText('3 changes to look at. 4 websites are watched.')).toBeTruthy()
  })

  it('says it in words when nothing is waiting', async () => {
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [{ ...ANALYST, batches: [], desk: { complaints: 0, returned: 0, further: 0, next: [], shared: null } }, 200] })
    expect(await screen.findByText('No complaint is waiting for a decision.')).toBeTruthy()
    expect(screen.getByText('No file uploaded yet.')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Open and decide' })).toBeNull()
  })

  it('a Reviewer starts with the longest wait and is told about decisions they cannot approve', async () => {
    let calls = 0
    open(ME_REVIEWER, '/', { 'GET /api/v1/dashboard': () => { calls += 1; return new Response(JSON.stringify(REVIEWER), { status: 200 }) } })
    expect(await screen.findByRole('heading', { name: 'loan.test, decided by SYNTHETIC Analyst One' })).toBeTruthy()
    expect(at('Check and approve')).toBe('/approvals?a=51')
    expect(at(/^1\s+Decisions to approve/)).toBe('/approvals')
    expect(at(/^1\s+Notices waiting for approval/)).toBe('/approvals?show=notices')
    expect(at(/^2\s+Rule changes to check/)).toBe('/approvals?show=rules')
    expect(at(/^3\s+High risk, not decided yet/)).toBe('/complaints?high=1')
    expect(screen.getByText('1 decision you took part in needs another Reviewer.')).toBeTruthy()
    expect(at('CMP-2026-0003')).toBe('/campaigns?id=3')
    expect(screen.getByText('2 websites added this week, 6 in all')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    await waitFor(() => expect(calls).toBe(2))
  })

  it('a Reviewer with nothing to approve is sent to the waiting notices; large numbers have commas', async () => {
    const quiet = { ...REVIEWER, desk: { ...REVIEWER.desk, can_approve: 0, own_waiting: 0, high: 123456, approvals: [] } }
    open(ME_REVIEWER, '/', { 'GET /api/v1/dashboard': [quiet, 200] })
    expect(await screen.findByRole('heading', { name: '1 notice is waiting for your approval' })).toBeTruthy()
    expect(at('Check the notices')).toBe('/approvals?show=notices')
    expect(at(/^1,23,456\s+High risk/)).toBe('/complaints?high=1')
  })

  it('an Auditor sees whether the log is unbroken and can check it now', async () => {
    open(ME_AUDITOR, '/', { 'GET /api/v1/dashboard': [AUDITOR, 200], 'POST /api/v1/audit/verify': [{ detail: 'x' }, 500] })
    expect(await screen.findByRole('heading', { name: 'The activity log is unbroken' })).toBeTruthy()
    expect(screen.getByText(/^1,762 entries checked/)).toBeTruthy()
    expect(screen.getByText('No failed sign-ins.')).toBeTruthy()
    expect(screen.getByText('SYNTHETIC Analyst One opened complaint text most often: 7 times.')).toBeTruthy()
    expect(at('Check an evidence file')).toBe('/verify')
    await userEvent.click(screen.getByRole('button', { name: 'Check the log now' }))
    expect(await screen.findByText('The check could not be run. Try again.')).toBeTruthy()
  })

  it('says a broken or never checked log plainly', async () => {
    open(ME_AUDITOR, '/', { 'GET /api/v1/dashboard': [{ ...AUDITOR, desk: { ...AUDITOR.desk, chain: { at: AT, valid: false, checked: 9 } } }, 200] })
    expect(await screen.findByRole('heading', { name: 'The activity log is broken' })).toBeTruthy()
    cleanup()
    open(ME_AUDITOR, '/', { 'GET /api/v1/dashboard': [{ ...AUDITOR, desk: { ...AUDITOR.desk, chain: null } }, 200] })
    expect(await screen.findByRole('heading', { name: 'The activity log has not been checked yet' })).toBeTruthy()
  })

  it('the Admin sees the system only: no case numbers, no file names, no search', async () => {
    open(ME_ADMIN, '/', { 'GET /api/v1/dashboard': [SYSTEM, 200] })
    expect(await screen.findByRole('heading', { name: 'Everything needed is working' })).toBeTruthy()
    expect(screen.getByText('Not needed for the main work: Local AI model: Not working')).toBeTruthy()
    expect(at(/^1\s+Accounts locked/)).toBe('/users')
    expect(at(/^2\s+Accounts not set up yet/)).toBe('/users')
    expect(screen.getByText('Files that stopped').parentElement!.textContent).toMatch(/^1/)
    expect(screen.getByText(/^Now: Offline\./)).toBeTruthy()
    expect(screen.queryByRole('search')).toBeNull()
    expect(screen.getAllByRole('link').some((a) => /queue|case|intake|websites/.test(a.getAttribute('href') ?? ''))).toBe(false)
  })

  it('says so when the facts cannot be read, and never shows zeros instead', async () => {
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [{ detail: 'x' }, 500] })
    expect(await screen.findByRole('button', { name: /try again/i })).toBeTruthy()
    expect(screen.queryByText('Complaints to decide')).toBeNull()
  })

  it('shows in Tamil', async () => {
    localStorage.setItem('thadam.language', 'ta')
    await i18n.changeLanguage('ta')
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [ANALYST, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'முகப்பு' })).toBeTruthy()
    expect(await screen.findByText('2 புகார்கள் உங்கள் முடிவுக்காகக் காத்திருக்கின்றன.')).toBeTruthy()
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
    open(ME_ANALYST, '/', { 'GET /api/v1/dashboard': [ANALYST, 200], 'GET /api/v1/search?q=quick': [HITS, 200] })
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
  const COUNTS = { to_decide: 18642, to_approve: 0, done: 3, all: 18645, returned: 0, further: 0 }
  const ask = (step: string, more = '') => `GET /api/v1/records?step=${step}&sort=newest&offset=0&limit=1${more}`
  const NUMBERS: Record<string, Reply> = {
    [ask('all')]: [{ counts: { ...COUNTS, all: 41 }, records: [], offset: 0, limit: 1 }, 200],
    [ask('done')]: [{ counts: COUNTS, records: [], offset: 0, limit: 1 }, 200],
    [ask('to_decide')]: [{ counts: COUNTS, records: [], offset: 0, limit: 1 }, 200],
    [ask('to_decide', '&level=high&batch_id=7')]: [{ counts: { ...COUNTS, to_decide: 12 }, records: [], offset: 0, limit: 1 }, 200],
    [ask('to_approve')]: [{ counts: COUNTS, records: [], offset: 0, limit: 1 }, 200],
  }
  const links = () => screen.getAllByRole('link').map((a) => a.getAttribute('href') ?? '')

  it('an Analyst gets the record and alert exports, not the audit log', async () => {
    open(ME_ANALYST, '/reports', NUMBERS)
    expect(await screen.findByRole('heading', { level: 1, name: 'Reports' })).toBeTruthy()
    expect((await screen.findByRole('link', { name: 'All records: CSV' })).getAttribute('href')).toBe('/api/v1/output-records.csv?step=all')
    expect(screen.getByText('41 records')).toBeTruthy()
    await userEvent.selectOptions(screen.getByLabelText('Which records'), 'Approved records')
    expect((await screen.findByRole('link', { name: 'Approved records: Excel' })).getAttribute('href')).toBe('/api/v1/output-records.xlsx?step=done')
    expect(link('New changes: CSV').getAttribute('href')).toBe('/api/v1/alerts.csv?state=open')
    expect(link('All changes: Excel').getAttribute('href')).toBe('/api/v1/alerts.xlsx')
    expect(links()).not.toContain('/api/v1/audit/events.csv')
  })

  it('a list over the limit or without records offers no file; a filter makes it small enough', async () => {
    open(ME_ANALYST, '/reports', NUMBERS)
    await screen.findByRole('link', { name: 'All records: CSV' })
    const user = userEvent.setup()
    await user.selectOptions(screen.getByLabelText('Which records'), 'Records to decide')
    expect(await screen.findByText('18,642 records. One file holds at most 2,000: choose a risk level or a file number.')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Records to decide: CSV' })).toBeNull()
    await user.selectOptions(screen.getByLabelText('Risk level'), 'High')
    await user.type(screen.getByLabelText('File number (optional)'), '7x') // digits only
    expect((await screen.findByRole('link', { name: 'Records to decide: CSV' })).getAttribute('href'))
      .toBe('/api/v1/output-records.csv?step=to_decide&level=high&batch_id=7')
    await user.selectOptions(screen.getByLabelText('Risk level'), 'Any level')
    await user.clear(screen.getByLabelText('File number (optional)'))
    await user.selectOptions(screen.getByLabelText('Which records'), 'Records waiting for approval')
    expect(await screen.findByText('0 records')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Records waiting for approval: CSV' })).toBeNull()
  })

  it('a count that could not be read is an error with no file, never zero', async () => {
    open(ME_ANALYST, '/reports', { [ask('all')]: [{ detail: 'x' }, 500] })
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'All records: CSV' })).toBeNull()
  })

  it('the Admin gets only the audit log; an Auditor gets everything', async () => {
    open(ME_ADMIN, '/reports')
    await screen.findByRole('heading', { level: 1, name: 'Reports' })
    expect(link('Activity log: CSV').getAttribute('href')).toBe('/api/v1/audit/events.csv')
    expect(links().some((h) => h.includes('output-records') || h.includes('alerts'))).toBe(false)
    cleanup()
    open(ME_AUDITOR, '/reports', NUMBERS)
    await screen.findByRole('heading', { level: 1, name: 'Reports' })
    await screen.findByRole('link', { name: 'All records: CSV' })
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
    expect(screen.queryByText('PLACEHOLDER - NOT THE OFFICIAL SCHEMA')).toBeNull() // the PS list is official
    const pick = (name: string) => userEvent.click(screen.getByRole('button', { name }))
    await pick('Fraud types')
    expect(screen.queryByText('Fake investment/trading website')).toBeNull()
    expect(screen.getByText('PLACEHOLDER - NOT THE OFFICIAL SCHEMA')).toBeTruthy()
    expect(screen.getByText('Investment scam')).toBeTruthy()
    await pick('Links between websites')
    expect(screen.getByText('Strong')).toBeTruthy()
    await pick('Watchlist changes')
    expect(screen.getByText('PLACEHOLDER - NOT THE OFFICIAL SCHEMA')).toBeTruthy()
    await pick('Status order')
    expect(within(screen.getByRole('region', { name: 'Status order' })).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Blacklisted', 'New'])
    await pick('Brands and allow list')
    expect(window.location.search).toBe('?list=brands')
    expect(screen.getByText('PLACEHOLDER - NOT THE OFFICIAL SCHEMA')).toBeTruthy()
    expect(screen.getByText('labbank-official.test')).toBeTruthy()
    expect(screen.getByText('None loaded.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /save|edit|add|delete/i })).toBeNull()
  })

  it('is not for an Analyst: the Dashboard is shown and the address corrected', async () => {
    open(ME_ANALYST, '/reference', { 'GET /api/v1/dashboard': [ANALYST, 200] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    await waitFor(() => expect(window.location.pathname).toBe('/'))
    expect(fetchMock.mock.calls.some((c) => String(c[0]).includes('/config/reference'))).toBe(false)
  })
})
