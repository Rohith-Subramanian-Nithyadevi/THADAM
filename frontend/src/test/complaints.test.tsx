// Redesign part 2: the one list of complaints. All data SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import { QueryClientProvider } from '@tanstack/react-query'
import { makeQueryClient } from '../api/query'
import WebsiteSteps from '../pages/WebsiteDecision'
import { shortName } from '../pages/ComplaintTable'
import i18n from '../i18n'
import { BATCHES, HEALTHY, LIMITS, ME_ANALYST, ME_AUDITOR, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const counts = { all: 3, to_decide: 1, returned: 1, to_approve: 0, further: 0, done: 0, no_website: 1 }
const base = { batch_id: 9, file_name: 'SYNTHETIC.csv', further: false, returned: false, category: 'Online Financial Fraud', sub_category: 'Loan', complaint_at: null,
  latest_revision_id: 11, has_text: true, latest_report: null }
const ROWS = [
  { ...base, id: 1, revision_id: 11, ack_no: 'SYNTHETIC-1', number: 1, row_no: 2, status: 'to_decide', returned: true, amount: '125000.00',
    websites: [{ site: 'loan.test', level: 'high', record_id: 5, step: 'to_decide' }, { site: 'odd.test', level: null, record_id: 6, step: 'to_decide' }] },
  { ...base, id: 2, revision_id: 12, ack_no: 'SYNTHETIC-2', number: 2, row_no: 3, status: 'no_website', amount: null, websites: [] },
  { ...base, id: 3, revision_id: 13, ack_no: 'SYNTHETIC-3', number: 3, row_no: 4, status: 'reading', amount: null, websites: [] },
]
const list = (q: string) => `GET /api/v1/complaints?${q}`
const ALL = 'show=all&offset=0&limit=25'

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/complaints?file=all')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const FIND = 'Complaint number, website or phone'
const open = async (me: unknown = ME_ANALYST, extra: Record<string, Reply> = {}) => {
  serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], 'GET /api/v1/batches': [{ batches: BATCHES, limits: LIMITS }, 200],
    'GET /api/v1/complaint-types': [{ types: [{ name: 'Job', count: 1 }, { name: 'Loan App', count: 2 }] }, 200],
    [list(ALL)]: [{ counts, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: ROWS }, 200], ...extra })
  render(<App />)
}

it('lists each complaint once, in words, with its place in the file', async () => {
  await open()
  const table = await screen.findByRole('table', { name: 'Complaints' })
  const [first, second, third] = within(table).getAllByRole('row').slice(1)
  expect(first.textContent).toContain('Complaint 1 (Excel row 2)')
  expect(first.textContent).toContain('₹1,25,000')
  expect(within(first).getByRole('link', { name: 'SYNTHETIC-1' }).getAttribute('href')).toBe('/complaints/11')
  expect(within(first).getByText('Sent back')).toBeTruthy()
  // One website per row: the one with the highest risk. The others are counted.
  expect(within(first).getByText('loan.test').parentElement!.textContent).toBe(`loan.test${i18n.t('dash.risk.high')}+1 more`)
  expect(within(first).queryByText('odd.test')).toBeNull()
  expect(within(first).getByText('+1 more')).toBeTruthy()
  // Every row names its Excel file, and the link opens the table of that file.
  expect(within(first).getByRole('link', { name: 'SYNTHETIC.csv' }).getAttribute('href')).toBe('/complaints?file=9')
  expect(within(second).getByText('No website named')).toBeTruthy()
  expect(within(third).getByText('Not read yet')).toBeTruthy()          // still waiting is not "no website"
})

it('a long file name keeps its end, where the date of a daily file is', () => {
  expect(shortName('SYNTHETIC_NCRP_daily_24-12-2026.csv')).toBe('SYNTHETIC_N…y_24-12-2026.csv')
  expect(shortName('SYNTHETIC.csv')).toBe('SYNTHETIC.csv')
})

it('a filter and a search go to the server and stay in the address', async () => {
  await open(ME_ANALYST, {
    [list('show=no_website&offset=0&limit=25')]: [{ counts, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: [ROWS[1]] }, 200],
    [list('show=no_website&offset=0&limit=25&find=9000')]: [{ counts: { ...counts, no_website: 0 }, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: [] }, 200],
  })
  await userEvent.click(await screen.findByRole('button', { name: 'No website (1)' }))
  await waitFor(() => expect(screen.queryByText('SYNTHETIC-1')).toBeNull())
  expect(window.location.search).toBe('?file=all&show=no_website')
  await userEvent.type(screen.getByLabelText('Complaint number, website or phone'), '9000{Enter}')
  expect(await screen.findByText('No complaint matches this choice.')).toBeTruthy()
})

it('a failed answer is an error, not an empty list', async () => {
  await open(ME_ANALYST, { [list(ALL)]: [{ complaints: [] }, 200] })
  await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy(), { timeout: 8000 })
  expect(screen.queryByText(/No complaints yet/)).toBeNull()
}, 10000)

it('an Auditor reads the list and is not offered an upload', async () => {
  await open(ME_AUDITOR)
  await screen.findByRole('table', { name: 'Complaints' })
  expect(screen.queryByRole('link', { name: 'File details' })).toBeNull()
  expect(fetchMock.mock.calls.some((c) => c[0] === '/api/v1/batches')).toBe(false)
})

const RECORD = { id: 5, complaint: { id: 1, ncrp_ack_no: 'SYNTHETIC-1', revision_id: 11, synthetic: true }, website: { id: 50, type: 'url', value: 'http://loan.test/a' },
  other_websites: [], state: 'under_review', website_type: null, fraud_type: null, approval: { state: 'none' }, proposal: null, decisions: [], approvals: [] }
const SITE = { site: 'loan.test', level: null, record_id: 5, step: 'to_decide', same: true,
  records: [{ id: 5, website_id: 50, value: 'http://loan.test/a', state: 'under_review' }, { id: 6, website_id: 51, value: 'loan.test', state: 'under_review' }] }
const steps = (extra: Record<string, Reply>) => {
  serve(fetchMock, {
    'GET /api/v1/websites/50/score': [{ score: null }, 200], 'GET /api/v1/websites/50/captures': [{ captures: [] }, 200],
    'GET /api/v1/records/5': [{ record: RECORD }, 200], 'GET /api/v1/website-types': [{ website_types: [] }, 200],
    'GET /api/v1/fraud-types': [{ categories: [], fraud_types: [] }, 200],
    [list('show=to_decide&offset=0&limit=25&batch_id=9')]: [{ counts, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: ROWS }, 200], ...extra })
  render(<QueryClientProvider client={makeQueryClient(() => undefined)}><WebsiteSteps complaint={1} batch={9} me={ME_ANALYST as never} onSessionEnded={() => undefined} /></QueryClientProvider>)
}

it('one decision goes to the whole website, then the next complaint opens', async () => {
  steps({ 'GET /api/v1/complaints/1/websites': [{ websites: [SITE] }, 200],
    'POST /api/v1/complaints/1/websites/5/decision': [{ records: [{ record_id: 5 }, { record_id: 6 }] }, 201] })
  // Not checked is said in words; it is never shown as safe.
  expect(await screen.findByText(/has not been checked yet. That does not mean it is safe/)).toBeTruthy()
  expect(await screen.findByText('THADAM has not visited this website.')).toBeTruthy()
  await userEvent.click(await screen.findByLabelText(new RegExp(i18n.t('case.action.mark_benign_false_positive'))))
  await userEvent.click(await screen.findByRole('button', { name: new RegExp(i18n.t('case.d.save_next')) }))
  await waitFor(() => expect(window.location.pathname).toBe('/complaints/12'))
  const posts = fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST').map((c) => c[0])
  expect(posts).toEqual(['/api/v1/complaints/1/websites/5/decision'])
})

it('a complaint without a website has nothing to decide', async () => {
  steps({ 'GET /api/v1/complaints/1/websites': [{ websites: [] }, 200] })
  expect(await screen.findByText(/names no website, so there is nothing to decide/)).toBeTruthy()
  expect(screen.queryByRole('heading', { name: 'Your decision' })).toBeNull()
})

it('records decided differently are both shown', async () => {
  steps({ 'GET /api/v1/complaints/1/websites': [{ websites: [{ ...SITE, same: false }] }, 200] })
  expect(await screen.findByText(/were decided differently/)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'http://loan.test/a' })).toBeTruthy()
})

it('step 4 explains each choice, keeps files folded, and shows no empty history', async () => {
  steps({ 'GET /api/v1/complaints/1/websites': [{ websites: [SITE] }, 200] })
  expect(await screen.findByText('This is a normal website, not a scam.')).toBeTruthy()
  expect(screen.getByText('Attach files (optional)').closest('details')!.open).toBe(false)
  expect(screen.queryByRole('heading', { name: 'History' })).toBeNull()
})

it('a website already decided shows the decision; the form opens only when asked', async () => {
  const decided = { ...RECORD, state: 'benign_false_positive', decisions: [{ id: 1, action: 'mark_benign_false_positive', by: 'someone', at: '2026-12-20T04:00:00Z', remarks: 'SYNTHETIC note', evidence: [] }] }
  steps({ 'GET /api/v1/complaints/1/websites': [{ websites: [{ ...SITE, step: 'done' }] }, 200], 'GET /api/v1/records/5': [{ record: decided }, 200] })
  const change = await screen.findByRole('button', { name: 'Change the decision' })
  expect(screen.getByText('SYNTHETIC note')).toBeTruthy()
  expect(screen.queryByRole('radio')).toBeNull()
  await userEvent.click(change)
  expect(screen.getAllByRole('radio').length).toBeGreaterThan(2)
})

it('the Filter window: every choice is asked of the server, kept in the address, shown in words and removable', async () => {
  await open(ME_ANALYST, { [list('show=all&offset=0&limit=25&high=true')]: [{ counts: { ...counts, all: 1 }, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: [ROWS[0]] }, 200] })
  await screen.findByText('SYNTHETIC-2')
  expect(screen.getByRole('searchbox', { name: FIND }).getAttribute('placeholder')).toBe(FIND)
  expect(screen.queryByRole('checkbox')).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Filter' }))
  let d = within(screen.getByRole('dialog', { name: 'Filter and sort' }))
  expect(screen.getByRole('dialog').parentElement!.closest('form')).toBeNull()                   // a form in a form reloads the page
  await userEvent.selectOptions(d.getByLabelText('Website risk'), 'High risk, not decided yet')
  await userEvent.click(d.getByRole('button', { name: 'Show complaints' }))
  await waitFor(() => expect(screen.queryByText('SYNTHETIC-2')).toBeNull())
  expect(screen.getByText('SYNTHETIC-1')).toBeTruthy()
  expect(window.location.search).toBe('?file=all&high=1')

  await userEvent.click(screen.getByRole('button', { name: 'Filter (1)' }))
  d = within(screen.getByRole('dialog'))
  expect((d.getByLabelText('Website risk') as HTMLSelectElement).value).toBe('high_open')
  await userEvent.selectOptions(d.getByLabelText('Website risk'), 'Low risk')
  await userEvent.selectOptions(d.getByLabelText('Money lost'), 'More than ₹10 lakh')
  await userEvent.selectOptions(await d.findByLabelText('What it is about'), await d.findByRole('option', { name: 'Loan App (2)' }))
  fireEvent.change(d.getByLabelText('From'), { target: { value: '2026-12-05' } })
  fireEvent.change(d.getByLabelText('To'), { target: { value: '2026-12-01' } })
  await userEvent.selectOptions(d.getByLabelText('Sort by'), 'Most money lost first')
  await userEvent.click(d.getByRole('button', { name: 'Show complaints' }))
  expect(d.getByRole('alert').textContent).toBe('The first date is after the last date.')      // stays open, nothing asked
  fireEvent.change(d.getByLabelText('To'), { target: { value: '2026-12-09' } })
  await userEvent.click(d.getByRole('button', { name: 'Show complaints' }))
  expect(Object.fromEntries(new URLSearchParams(window.location.search))).toEqual({ file: 'all', risk: 'low', money: 'over_10l', about: 'Loan App',
    date_from: '2026-12-05', date_to: '2026-12-09', sort: 'amount_desc' })
  await waitFor(() => expect(fetchMock.mock.calls.map((c) => c[0])).toContain(
    '/api/v1/complaints?show=all&offset=0&limit=25&risk=low&money=over_10l&about=Loan+App&date_from=2026-12-05&date_to=2026-12-09&sort=amount_desc'))
  const chips = within(screen.getByRole('group', { name: 'Filters in use' }))
  expect(chips.getAllByRole('button').map((b) => b.textContent)).toEqual(
    ['Low risk', 'Money lost: More than ₹10 lakh', 'Loan App', 'From 5 Dec 2026', 'Up to 9 Dec 2026', 'Most money lost first', 'Clear all'])
  await userEvent.click(chips.getByRole('button', { name: 'Remove filter: Low risk' }))
  expect(new URLSearchParams(window.location.search).has('risk')).toBe(false)
  await userEvent.click(chips.getByRole('button', { name: 'Clear all' }))
  expect(window.location.search).toBe('?file=all')
  expect(screen.queryByRole('group', { name: 'Filters in use' })).toBeNull()
})

it('an address with unknown filter values is read without them', async () => {
  window.history.replaceState(null, '', '/complaints?file=all&risk=safe&money=x&sort=id&date_from=2026-13-45')
  await open()
  expect(await screen.findByText('SYNTHETIC-1')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Filter' })).toBeTruthy()
})

it('a website with too little checked says so: never a low risk, never "safe"', async () => {
  const rows = [{ ...ROWS[0], websites: [ROWS[0].websites[1]] }]
  await open(ME_ANALYST, { [list(ALL)]: [{ counts, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: rows }, 200] })
  expect((await screen.findByText('odd.test')).parentElement!.textContent).toBe(`odd.test${i18n.t('risk.not_enough')}`)
})

it('only the choices that hold a complaint are offered', async () => {
  await open()
  await screen.findByRole('table', { name: 'Complaints' })
  const names = within(screen.getByRole('group', { name: 'Show' })).getAllByRole('button').map((b) => b.textContent)
  expect(names).toEqual(['All (3)', 'To decide (1)', 'Sent back (1)', 'No website (1)'])
})
