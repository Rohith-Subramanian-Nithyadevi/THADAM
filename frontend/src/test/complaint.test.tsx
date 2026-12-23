// Stage 4 (DECISIONS C56): one file's progress and complaints, and the Complaint Intelligence layer.
// Every file, number and complaint here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { BATCHES, HEALTHY, ME_ANALYST, ME_AUDITOR, NARRATIVE, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const B = BATCHES[2] // id 7, completed with errors

beforeEach(async () => {
  localStorage.clear()
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const calls = (method: string, path: string) =>
  fetchMock.mock.calls.filter((c) => c[0] === path && (c[1]?.method ?? 'GET') === method)

const PROGRESS = (active: boolean, extra: Record<string, unknown> = {}) => ({
  batch_id: 7, batch_state: 'completed_with_errors', network_mode: 'lab', active,
  steps: {
    rows: { total: 200, done: 195, quarantined: 5, error: 0, waiting: 0 },
    extracted: { total: 195, done: 195, nothing_found: 12, waiting: 0, state: 'done' },
    roles: { total: 195, labelled: 180, needs_human: 9, no_text: 6, waiting: 0, state: 'done' },
    compared: { state: 'done', identifiers: 310 },
    visits: { websites: 40, planned: 40, waiting: active ? 4 : 0, done: active ? 36 : 40, failed: 0, outcomes: { success: 30, page_unavailable: 6 } },
    lookups: { domains: 38, planned: 38, waiting: 0, done: 38, failed: 0 },
    scored: { websites: 52, done: 52, waiting: 0, failed: 0 },
    suggestions: { records: 60, done: 60, abstained: 3, waiting: 0 },
    ...extra,
  },
})

const CROW = (rev: number, extra: Record<string, unknown> = {}) => ({
  row_no: rev - 1000, revision_id: rev, ack_no: `SYNTHETIC-20261201${String(rev - 1000).padStart(5, '0')}`, kind: 'new',
  types: { url: 1, upi_vpa: 1, phone: 2 }, total: 4, websites: 1, extracted: true, role_pass: 'labelled', seen_before: 1,
  reviewed: false, ...extra,
})
const COUNTS = { all: 3, nothing_found: 1, ai_unsure: 1, waiting: 0, new: 3, updated: 0, reviewed: 0 }
const LIST = { counts: COUNTS, complaints: [CROW(1002), CROW(1003, { total: 0, types: {}, websites: 0 }), CROW(1004, { role_pass: 'needs_human' })] }
const LIST_URL = (q = 'show=all&offset=0&limit=50') => `GET /api/v1/batches/7/complaints?${q}`

const DETAILS = {
  revision_id: 1002, complaint_id: 502, ack_no: 'SYNTHETIC-2026120100002', is_synthetic: true, latest_revision_id: 1002,
  complaint_at: '2026-12-01T04:30:00+00:00', incident_at: '2026-11-30T04:00:00+00:00', category: 'Online Financial Fraud',
  sub_category: 'UPI Related Frauds', sub_sub_category: null, state: 'Tamil Nadu', district: 'Chennai',
  police_station: 'Cyber Crime Police Station, Chennai', complainant_mobile_mask: '******0101', amount: '2000.00',
  amount_raw: '2000.00', lost_money: true, lost_crypto: null, reported_by: null, ncrp_status: 'Registered',
  narrative_lang: 'en', has_narrative: true, saved_at: '2026-12-12T05:36:00+00:00', batch_id: 7, file_name: B.file_name,
  row_no: 2, first_seen: '2026-12-12T05:35:00+00:00',
  revisions: [{ revision_id: 1002, saved_at: '2026-12-12T05:36:00+00:00', batch_id: 7, file_name: B.file_name }],
  records: [{ record_id: 41, indicator_id: 900, website: 'https://quickprofit-trade.test/join' }],
}
const text = NARRATIVE.text // 'I paid Rs 2,000 to quickprofit.desk@labupi. Call me on ...'
const at = text.indexOf('quickprofit.desk@labupi')
const IDS = {
  revision_id: 1002, identifiers: [
    { sighting_id: 1, indicator_id: 901, type: 'upi_vpa', value: 'quickprofit.desk@labupi', display: 'quickprofit.desk@labupi',
      source_field: 'narrative', span: [at, at + 23], extractor: 'regex', role: 'payment_destination', role_source: 'model',
      status: null, other_complaints: 2, review: null },
    { sighting_id: 2, indicator_id: 900, type: 'url', value: 'https://quickprofit-trade.test/join', display: 'https://quickprofit-trade.test/join',
      source_field: 'suspect_website_url', span: null, extractor: 'structured_field', role: 'scam_site', role_source: 'form',
      status: null, other_complaints: 0,
      review: { action: 'reject', role: null, reason: 'SYNTHETIC genuine page', by: 'SYNTHETIC Analyst One', at: '2026-12-12T06:00:00+00:00' } },
  ],
}
const READING = {
  id: 5, created_at: '2026-12-12T06:10:00+00:00', abstained: false, why_abstained: null,
  summary: 'The complainant paid after a call.', points: [{ kind: 'payment', words: 'I paid Rs 2,000', span: [0, 15] }],
  fraud_types: [{ code: 'upi', confidence: '0.70', label: 'SYNTHETIC UPI fraud', label_ta: 'SYNTHETIC UPI மோசடி' }],
  checks: { points_dropped: 1, summary_dropped: null, orders_removed: 0 }, model: 'thadam-roles', prompt_version: 'reading-2026.12.21a',
  synthetic: true,
}

function start(path: string, routes: Record<string, Reply>, me: unknown = ME_ANALYST) {
  window.history.replaceState(null, '', path)
  serve(fetchMock, {
    'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], [`GET /api/v1/batches/7`]: [B, 200], ...routes,
  })
  render(<App />)
}

describe('One file: progress', () => {
  it('lists the eight steps with words, and an empty count is never "clean"', async () => {
    start('/intake/7', { 'GET /api/v1/batches/7/progress': [PROGRESS(false), 200] })
    const list = await screen.findByRole('list')
    const items = within(list).getAllByRole('listitem')
    expect(items).toHaveLength(8)
    expect(items[1].textContent).toContain('195 of 195 complaints read; 12 had no identifier.')
    expect(items[2].textContent).toContain('Needs a look')
    expect(items[4].textContent).toContain('Results: Success 30')
    expect(screen.getByText('Nothing is waiting. This page does not update by itself.')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: `About: ${i18n.t('ci.p.title')}` }))
    expect(screen.getByRole('note').textContent).toMatch(/An empty count never means the complaint or the website is safe/)
  })

  it('polls every 5 s only while something waits', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let n = 0
    start('/intake/7', {
      'GET /api/v1/batches/7/progress': () => {
        n += 1
        return new Response(JSON.stringify(PROGRESS(n < 2)), { status: 200 })
      },
    })
    expect(await screen.findByText('Updates every 5 seconds while something is waiting.')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(5200)
    expect(await screen.findByText('Nothing is waiting. This page does not update by itself.')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(15000)
    expect(n).toBe(2)
  })

  it('says when an officer decided cases before the AI was asked, and does not call them waiting', async () => {
    start('/intake/7', { 'GET /api/v1/batches/7/progress': [PROGRESS(false, {
      suggestions: { records: 60, done: 58, abstained: 3, decided_first: 2, waiting: 0 } }), 200] })
    const line = (await screen.findByText(/An officer decided 2 before the AI was asked\./)).closest('li, tr')!
    expect(line.textContent).toContain('Done')
    expect(line.textContent).not.toContain('Waiting')
  })

  it('offline says visits are not attempted, never safe', async () => {
    start('/intake/7', { 'GET /api/v1/batches/7/progress': [{ ...PROGRESS(false), network_mode: 'offline' }, 200] })
    expect(await screen.findByText(/websites are not visited and lookups wait.*never as safe/)).toBeTruthy()
  })
})

describe('One file: complaints', () => {
  it('filters by what was found and keeps the choice in the address', async () => {
    start('/intake/7?tab=complaints', {
      [LIST_URL()]: [LIST, 200],
      [LIST_URL('show=nothing_found&offset=0&limit=50')]: [{ counts: COUNTS, complaints: [LIST.complaints[1]] }, 200],
    })
    const table = await screen.findByRole('table', { name: 'Complaints in this file' })
    expect(within(table).getByText('Nothing found')).toBeTruthy()
    expect(within(table).getByText('AI unsure')).toBeTruthy()
    expect(within(table).getAllByText('1 website · 1 payment detail · 2 contacts')).toHaveLength(2)
    await userEvent.click(screen.getByRole('button', { name: 'Nothing found (1)' }))
    expect(window.location.search).toBe('?tab=complaints&show=nothing_found')
    expect(await screen.findAllByRole('row')).toHaveLength(2)
    const link = screen.getByRole('link', { name: 'SYNTHETIC-2026120100003' })
    expect(link.getAttribute('href')).toBe('/complaints/1003?batch=7&show=nothing_found')
  })
})

describe('Complaint Intelligence layer', () => {
  const routes = (extra: Record<string, Reply> = {}) => ({
    'GET /api/v1/revisions/1002/details': [DETAILS, 200] as Reply,
    'GET /api/v1/revisions/1002/identifiers': [IDS, 200] as Reply,
    'GET /api/v1/revisions/1002/reading': [{ reading: null, requested: false, prompt_version: 'x', advice_only: true }, 200] as Reply,
    'GET /api/v1/revisions/1002/narrative': [NARRATIVE, 200] as Reply,
    [LIST_URL()]: [LIST, 200] as Reply,
    ...extra,
  })

  it('shows facts and grouped identifiers with method, whose (AI marked) and seen-before; no text until asked', async () => {
    start('/complaints/1002?batch=7', routes())
    expect(await screen.findByRole('heading', { level: 1, name: 'SYNTHETIC-2026120100002' })).toBeTruthy()
    const ids = await screen.findByRole('region', { name: 'Scam details found' })
    expect(within(ids).getByRole('heading', { name: /Money went to/ })).toBeTruthy()
    const upi = (await within(ids).findByText('quickprofit.desk@labupi')).closest('li')!
    expect(within(upi).getByText('AI')).toBeTruthy() // the AI marker in front of the role
    expect(upi.textContent).not.toContain('Text, rules') // how it was found opens with the row
    await userEvent.click(within(upi).getByRole('button', { name: /^Change / }))
    expect(upi.textContent).toContain('Text, rules')
    expect(upi.textContent).toContain('Also in 2 other complaints')
    const url = within(ids).getByText('https://quickprofit-trade.test/join', { selector: 'span' }).closest('li')!
    await userEvent.click(within(url).getByRole('button', { name: /^Change / }))
    expect(url.textContent).toContain('Form field')
    expect(url.textContent).toContain('Rejected by SYNTHETIC Analyst One')
    expect(calls('GET', '/api/v1/revisions/1002/narrative')).toEqual([])
    expect(calls('GET', '/api/v1/revisions/1002/suspect-details')).toEqual([])
    expect(screen.getByRole('link', { name: 'Next' }).getAttribute('href')).toBe('/complaints/1003?batch=7')
  })

  it('Next goes on to the following page of the list, and keeps its place in the address', async () => {
    const first = Array.from({ length: 50 }, (_, i) => CROW(953 + i)) // 1002 is the last of the page
    const counts = { ...COUNTS, all: 51 }
    start('/complaints/1002?batch=7', { ...routes(), [LIST_URL()]: [{ ...LIST, counts, complaints: first }, 200],
      [LIST_URL('show=all&offset=50&limit=50')]: [{ ...LIST, counts, complaints: [CROW(1003)] }, 200] })
    expect(await screen.findByText('50 of 51')).toBeTruthy()
    expect((await screen.findByRole('link', { name: 'Next' })).getAttribute('href')).toBe('/complaints/1003?batch=7&offset=50')
    expect(screen.getByRole('link', { name: 'Previous' }).getAttribute('href')).toBe('/complaints/1001?batch=7')
  })

  it('complaint text on request: identifiers highlighted, text never read as HTML', async () => {
    start('/complaints/1002?batch=7', routes())
    await userEvent.click(await screen.findByRole('button', { name: 'Show complaint text' }))
    const panel = await screen.findByRole('region', { name: 'Complaint text' })
    const mark = panel.querySelector('mark')!
    expect(mark.textContent).toBe('quickprofit.desk@labupi')
    expect(panel.querySelector('b')).toBeNull()
    expect(calls('GET', '/api/v1/revisions/1002/narrative')).toHaveLength(1)
  })

  it('reject needs a reason; the mark is sent and the list reloads', async () => {
    let marks = 0
    start('/complaints/1002?batch=7', routes({
      'POST /api/v1/revisions/1002/identifier-marks': () => {
        marks += 1
        return new Response(JSON.stringify({ review_id: 9 }), { status: 201 })
      },
    }))
    const ids = await screen.findByRole('region', { name: 'Scam details found' })
    const upi = (await within(ids).findByText('quickprofit.desk@labupi')).closest('li')!
    await userEvent.click(within(upi).getByRole('button', { name: /^Change / }))
    await userEvent.click(within(upi).getByRole('button', { name: 'Reject' }))
    await userEvent.type(within(upi).getByLabelText('Why reject it (required)'), 'SYNTHETIC not the suspect')
    await userEvent.click(within(upi).getByRole('button', { name: 'Reject' }))
    expect(marks).toBe(1)
    const [, init] = calls('POST', '/api/v1/revisions/1002/identifier-marks')[0]
    expect(JSON.parse(String(init.body))).toEqual({ sighting_id: 1, action: 'reject', reason: 'SYNTHETIC not the suspect' })
    expect(calls('GET', '/api/v1/revisions/1002/identifiers').length).toBeGreaterThan(1)
  })

  it('the same identifier found twice is one row; a mark goes to both sightings', async () => {
    const twice = { revision_id: 1002, identifiers: [IDS.identifiers[0],
      { ...IDS.identifiers[0], sighting_id: 3, source_field: 'suspect_upi_id', span: null, extractor: 'structured_field' }] }
    start('/complaints/1002?batch=7', routes({
      'GET /api/v1/revisions/1002/identifiers': [twice, 200],
      'POST /api/v1/revisions/1002/identifier-marks': [{ review_id: 9 }, 201],
    }))
    const ids = await screen.findByRole('region', { name: 'Scam details found' })
    await within(ids).findByText('quickprofit.desk@labupi')
    expect(within(ids).getAllByRole('listitem')).toHaveLength(1)
    await userEvent.click(within(ids).getByRole('button', { name: /^Change / }))
    expect(within(ids).getByRole('listitem').textContent).toContain('Text, rules, Form field')
    await userEvent.click(within(ids).getByRole('button', { name: 'Confirm' }))
    const sent = calls('POST', '/api/v1/revisions/1002/identifier-marks').map(([, i]) => JSON.parse(String(i.body)).sighting_id)
    expect(sent).toEqual([1, 3])
  })

  it('a refused add shows the server reason', async () => {
    start('/complaints/1002?batch=7', routes({
      'POST /api/v1/revisions/1002/identifiers': [{ detail: 'value_not_recognised' }, 422],
    }))
    await userEvent.click(await screen.findByRole('button', { name: 'Add one that was missed' }))
    await userEvent.type(screen.getByLabelText('Value, as written'), 'not a site')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByText(/THADAM does not recognise this value as that kind/)).toBeTruthy()
  })

  it('the AI reading is asked for, marked as AI and changes nothing', async () => {
    let asked = false
    start('/complaints/1002?batch=7', routes({
      'POST /api/v1/revisions/1002/reading': () => {
        asked = true
        return new Response(JSON.stringify({ requested: true, already_waiting: false }), { status: 202 })
      },
      'GET /api/v1/revisions/1002/reading': () => new Response(JSON.stringify(
        asked ? { reading: READING, requested: false, prompt_version: 'x', advice_only: true }
          : { reading: null, requested: false, prompt_version: 'x', advice_only: true }), { status: 200 }),
    }))
    await userEvent.click(await screen.findByRole('button', { name: 'Ask the AI to read this complaint' }))
    const box = await screen.findByRole('region', { name: 'AI suggestion' })
    expect(await within(box).findByText('The complainant paid after a call.')).toBeTruthy()
    expect(within(box).getByText(/AI suggestion: check before use|check before use/)).toBeTruthy()
    expect(box.textContent).toContain('“I paid Rs 2,000”')
    expect(box.textContent).toContain('It changes no score, role or decision.')
  })

  it('an Auditor sees facts and identifiers, but no text, suspect details, reading or mark buttons', async () => {
    start('/complaints/1002', routes(), ME_AUDITOR)
    const ids = await screen.findByRole('region', { name: 'Scam details found' })
    await within(ids).findByText('quickprofit.desk@labupi')
    expect(screen.queryByRole('button', { name: 'Show complaint text' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Show suspect details' })).toBeNull()
    expect(within(ids).getAllByRole('button').every((b) => b.textContent === 'More')).toBe(true)
    for (const b of within(ids).getAllByRole('button')) await userEvent.click(b)
    expect(within(ids).queryByRole('button', { name: 'Confirm' })).toBeNull()
    expect(calls('GET', '/api/v1/revisions/1002/reading')).toEqual([])
    expect(screen.getByText(/As Auditor you see the facts and the scam details/)).toBeTruthy()
  })
})
