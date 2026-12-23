// Redesign part 3: what waits for a second officer. All data SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { HEALTHY, ME_ANALYST, ME_REVIEWER, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const AT = '2026-12-22T06:00:00+00:00'
const W = { record_id: 5, complaint_id: 1, revision_id: 11, ack_no: 'SYNTHETIC-1', website: 'loan.test', records: 2, own: false,
  decided_by: 'SYNTHETIC Analyst One', state: 'benign_false_positive', type_ps: null, type_ta: null, decided_at: AT, remarks: 'SYNTHETIC reason text', level: null }
const MINE = { ...W, record_id: 6, complaint_id: 2, revision_id: 12, website: 'mine.test', own: true }
const LIST = 'GET /api/v1/approvals?offset=0&limit=25'
const BASE: Record<string, Reply> = {
  'GET /api/v1/auth/me': [ME_REVIEWER, 200], 'GET /api/v1/health': [HEALTHY, 200],
  [LIST]: [{ can_approve: 1, own_waiting: 1, approvals: [W, MINE] }, 200],
  'GET /api/v1/rule-configs': [{ configs: [{ id: 4, version: 4, state: 'draft', sha256: 'x', note: 'SYNTHETIC change', authored_by: 'admin', activated_by: null, activated_at: null, created_at: AT }] }, 200],
}

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/approvals')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })
const open = (extra: Record<string, Reply> = {}) => { serve(fetchMock, { ...BASE, ...extra }); render(<App />) }

it('shows the first waiting decision with its reason, and says which ones need another Reviewer', async () => {
  open()
  const list = await screen.findByRole('list', { name: 'Waiting for approval' })
  const [first, second] = within(list).getAllByRole('button')
  expect(first.getAttribute('aria-current')).toBe('true')
  expect(first.textContent).not.toContain('Yours')
  expect(second.textContent).toContain('Yours: another Reviewer must approve')
  expect(screen.getByRole('heading', { name: 'Reason given by SYNTHETIC Analyst One' })).toBeTruthy()
  expect(screen.getByText('SYNTHETIC reason text')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Read complaint SYNTHETIC-1' }).getAttribute('href')).toBe('/complaints/11')
  expect(screen.getByRole('button', { name: 'Decisions (2)' })).toBeTruthy()
  await userEvent.click(second)
  expect(window.location.search).toBe('?a=6')
  expect(screen.getByRole('link', { name: 'Read complaint SYNTHETIC-1' }).getAttribute('href')).toBe('/complaints/12')
})

it('rule changes that wait are listed with a link to the rules', async () => {
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Rule changes (1)' }))
  expect(screen.getByText('Rules, version 4')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Open the rules' }).getAttribute('href')).toBe('/rules')
})

it('says when nothing waits; a failed answer is an error, never "nothing"', async () => {
  open({ [LIST]: [{ can_approve: 0, own_waiting: 0, approvals: [] }, 200] })
  expect(await screen.findByText('No decision is waiting for approval.')).toBeTruthy()
  cleanup()
  open({ [LIST]: [{ detail: 'x' }, 500] })
  expect(await screen.findByRole('button', { name: /try again/i })).toBeTruthy()
  expect(screen.queryByText('No decision is waiting for approval.')).toBeNull()
})

it('an Analyst is not offered the screen and it asks the server for nothing', async () => {
  open({ 'GET /api/v1/auth/me': [ME_ANALYST, 200] })
  await screen.findByRole('navigation', { name: 'Main menu' })
  expect(screen.queryByRole('link', { name: 'Approvals' })).toBeNull()
  expect(fetchMock.mock.calls.some((c) => String(c[0]).startsWith('/api/v1/approvals'))).toBe(false)
})

it('the reason, the check and the approval are on one page; approving is sent for the whole website', async () => {
  const record = { id: 5, complaint: { id: 1, ncrp_ack_no: 'SYNTHETIC-1', revision_id: 11, synthetic: true }, website: { id: 50, type: 'url', value: 'http://loan.test/a' },
    other_websites: [], state: 'benign_false_positive', website_type: null, fraud_type: null, approval: { state: 'pending' }, proposal: null, approvals: [],
    decisions: [{ id: 1, action: 'mark_benign_false_positive', by: 'demo.analyst1', at: AT, remarks: 'SYNTHETIC reason text', evidence: [] }] }
  open({ 'GET /api/v1/complaints/1/websites': [{ websites: [{ site: 'loan.test', level: null, record_id: 4, step: 'to_approve', same: true,       // the website opens with another address than the waiting one
      records: [{ id: 4, website_id: 50, value: 'loan.test', state: 'benign_false_positive' }, { id: 5, website_id: 50, value: 'http://loan.test/a', state: 'benign_false_positive' }] }] }, 200],
    'GET /api/v1/records/5': [{ record }, 200], 'GET /api/v1/websites/50/score': [{ score: null }, 200], 'GET /api/v1/websites/50/captures': [{ captures: [] }, 200],
    'POST /api/v1/complaints/1/websites/5/approval': [{ records: [{ record_id: 5 }] }, 201] })
  expect(await screen.findByText(/has not been checked yet. That does not mean it is safe/)).toBeTruthy()
  expect(screen.queryByRole('radio')).toBeNull()                      // a Reviewer approves here; no new decision form
  await userEvent.click(await screen.findByRole('button', { name: i18n.t('case.a.approve') }))
  expect(fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST').map((c) => c[0])).toEqual(['/api/v1/complaints/1/websites/5/approval'])
})
