// F16: the blacklist answer in the Domain tab, and the Admin's list page. Everything here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import BlacklistBox from '../pages/BlacklistBox'
import { HEALTHY, ME_ADMIN, ME_ANALYST, jsonResponse, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const AT = '2026-12-15T06:00:00+00:00'
const NOTHING = {
  blacklisted_domain: null, source: null, blacklist_time: null, category: null, reliability: null,
  previous_complaints: 2, previous_actions: 0, related_blacklisted: [],
}
const LISTED = {
  state: 'confirmed_blacklisted', state_label: 'Confirmed Blacklisted', reason: { en: 'It is listed.', ta: 'பட்டியலில் உள்ளது.' },
  items: { ...NOTHING, blacklisted_domain: 'quickprofit-trade.test', source: 'Lab feed', category: 'investment scam', reliability: 0.9,
    blacklist_time: { listed_at: AT, copy_refreshed_at: AT },
    related_blacklisted: [{ domain: 'quickprofit-trades.test', link: 'lookalike', why: 'Look-alike names (edit_distance)' }] },
  sources: [{ source: 'lab', name: 'Lab feed', current: true, refreshed_at: AT, listed: true }],
}
const list = (extra: Record<string, unknown> = {}) => ({
  code: 'wing_list', name: 'Wing list', kind: 'file_list', reliability: 0.9, ttl_hours: 720, licence_note: 'PLACEHOLDER',
  authorised: true, enabled: false, lab_only: false, is_placeholder: true, entries: 0, in_use: false, current: false,
  refreshed_at: null, last_status: null, last_detail: null, ...extra,
})

beforeEach(async () => {
  localStorage.clear()
  vi.stubGlobal('fetch', fetchMock)
  await i18n.changeLanguage('en')
})
afterEach(() => {
  cleanup()
  fetchMock.mockReset()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

const box = (body: unknown, status = 200) => {
  serve(fetchMock, { 'GET /api/v1/domains/5/blacklist': [body, status] })
  render(<BlacklistBox site={5} onSessionEnded={() => undefined} />)
}
const cell = (name: string) => within(screen.getByRole('rowheader', { name }).closest('tr') as HTMLElement)

describe('Blacklist check in the case view', () => {
  it('a listed domain shows the state and every PS (f) item', async () => {
    box(LISTED)
    expect(await screen.findByText('Confirmed Blacklisted')).toBeTruthy()
    expect(cell('Blacklisted domain').getByText('quickprofit-trade.test')).toBeTruthy()
    expect(cell('Source of blacklist information').getByText('Lab feed')).toBeTruthy()
    expect(cell('Date/time of blacklisting').getByText(/^listed 15 Dec/)).toBeTruthy()
    expect(cell('Category of blacklist/threat').getByText('investment scam')).toBeTruthy()
    expect(cell('Reliability/confidence of source').getByText('0.90')).toBeTruthy()
    expect(cell('Previous complaint references').getByText('2')).toBeTruthy()
    expect(cell('Previous action taken').getByText('0')).toBeTruthy()
    expect(cell('Related blacklisted domains').getByText('quickprofit-trades.test')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: `About: ${i18n.t('blacklist.title')}` }))
    expect(screen.getByRole('note').textContent).toMatch(/not, by itself, a finding of fraud/)
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('an out-of-date copy is Unknown, never Not Found', async () => {
    box({ ...LISTED, state: 'unknown', reason: { en: 'Old copy.', ta: 'பழையது' }, items: NOTHING,
      sources: [{ source: 'lab', name: 'Lab feed', current: false, refreshed_at: AT, listed: false }] })
    expect(await screen.findByText('Unknown')).toBeTruthy()
    expect(screen.queryByText('Not Found')).toBeNull()
    expect(cell('Sources checked').getByText(/no current copy/)).toBeTruthy()
  })

  it('a failed answer is an error, not an empty one', async () => {
    box({ detail: 'x' }, 500)
    expect((await screen.findByRole('alert')).textContent).toContain('could not be loaded')
  })
})

describe('Blacklists page (Admin)', () => {
  const open = (me: unknown, routes: Record<string, Reply>) => {
    window.history.replaceState(null, '', '/blacklists')
    serve(fetchMock, { 'GET /api/v1/health': [HEALTHY, 200], 'GET /api/v1/auth/me': [me, 200], ...routes })
    render(<App />)
  }

  it('loads a list, then switches it on', async () => {
    let now = list()
    open(ME_ADMIN, {
      'GET /api/v1/intel-sources': () => jsonResponse({ sources: [now] }),
      'POST /api/v1/intel-sources/wing_list/list': () => {
        now = list({ entries: 3, refreshed_at: AT })
        return jsonResponse({ refresh_id: 1, entries: 3, bad_rows: 1 }, 201)
      },
      'POST /api/v1/intel-sources/wing_list/enabled': (init) => {
        expect(JSON.parse(String(init?.body))).toEqual({ enabled: true })
        now = list({ entries: 3, refreshed_at: AT, enabled: true, in_use: true, current: true })
        return jsonResponse({ code: 'wing_list', enabled: true })
      },
    })
    const user = userEvent.setup()
    expect(await screen.findByText('Never loaded')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Load the list' }))
    expect(screen.getByRole('alert').textContent).toBe('Choose a file first.')
    await user.upload(screen.getByLabelText(/List file for/), new File(['value\nx.test\n'], 'SYNTHETIC.csv', { type: 'text/csv' }))
    await user.click(screen.getByRole('button', { name: 'Load the list' }))
    expect(await screen.findByText('Loaded: 3 entries, 1 rows could not be read.')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Switch on: Wing list' }))
    expect(await screen.findByText('In use')).toBeTruthy()
  })

  it('a refused list says why and that the old copy is kept', async () => {
    open(ME_ADMIN, {
      'GET /api/v1/intel-sources': [{ sources: [list()] }, 200],
      'POST /api/v1/intel-sources/wing_list/list': [{ detail: { code: 'list_refused', reason: 'list has no usable entry' } }, 422],
    })
    const user = userEvent.setup()
    await user.upload(await screen.findByLabelText(/List file for/), new File(['x'], 'SYNTHETIC.csv', { type: 'text/csv' }))
    await user.click(screen.getByRole('button', { name: 'Load the list' }))
    expect((await screen.findByRole('alert')).textContent).toBe('The list was not loaded: list has no usable entry. The old copy is kept.')
  })

  it('in use with an old copy is not shown as fine; a lab list outside the lab is not in use', async () => {
    open(ME_ADMIN, { 'GET /api/v1/intel-sources': [{ sources: [
      list({ enabled: true, in_use: true, last_status: 'timeout', last_detail: 'no answer in 10 s' }),
      list({ code: 'lab', name: 'Lab', kind: 'lab_feed', enabled: true, lab_only: true })] }, 200] })
    expect(await screen.findByText('In use, but the copy is missing or out of date')).toBeTruthy()
    expect(screen.getByText('Last try failed: no answer in 10 s')).toBeTruthy()
    expect(screen.getByText('Used only in lab mode')).toBeTruthy()
  })

  it('is not there for an Analyst', async () => {
    open(ME_ANALYST, {})
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Blacklists' })).toBeNull()
    // The address is corrected just after the screen is shown, so wait for it.
    await waitFor(() => expect(window.location.pathname).toBe('/'))
  })
})
