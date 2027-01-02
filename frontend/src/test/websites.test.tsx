// Stage 5 (DECISIONS C57): Websites list, website profile, Identifiers. Every website, number and value is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { align } from '../ui/SideBySide'
import { HEALTHY, ME_ANALYST, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()

beforeEach(async () => {
  localStorage.clear()
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const SCORE = (level: string | null, extra: Record<string, unknown> = {}) => ({
  level, red_flag_pct: level ? '62.50' : null, pct_label: level ? '62.50%' : 'Not enough data', coverage_pct: '70.00',
  payment_risk_pct: '55.00', red_flags: 5, evaluated_criteria: 20, applicable_criteria: 31, ...extra,
})
const ROW = (name: string, id: number, extra: Record<string, unknown> = {}) => ({
  name, id, addresses: 1, other_names: [], complaints: 1, records: 1, review: { to_decide: 1, to_approve: 0, done: 0 },
  first_at: '2026-12-12T05:35:00+00:00', last_at: '2026-12-12T05:35:00+00:00', score: SCORE('high'), status: 'previously_reported',
  blacklist: 'not_found', visit: { outcome: 'success', at: '2026-12-12T06:00:00+00:00', waiting: false }, watching: false,
  ai_type: { code: 'fake_banking_financial', confidence: '0.80', label_ps: 'SYNTHETIC Fake banking', label_ta: 'SYNTHETIC போலி வங்கி' },
  ...extra,
})
const LIST = {
  total: 2, offset: 0, limit: 50, websites: [
    ROW('kyc-update-labbank.test', 77, { addresses: 3, complaints: 6, score: SCORE('critical') }),
    ROW('green-garden-tips.test', 78, { score: null, ai_type: null, blacklist: 'unknown', visit: { outcome: null, at: null, waiting: true } }),
  ],
}

const FLAG = (id: number, weight: number, result: boolean | null, reason: string) => ({
  id, rule_code: `R${id}`, title_en: `SYNTHETIC rule ${id}`, title_ta: `SYNTHETIC விதி ${id}`, ps_reference: null, family: 'content',
  weight, applicable: true, result, reason_en: reason, reason_ta: `${reason} (TA)`, evidence: null, human: null,
})
const FULL_SCORE = {
  score: {
    ...SCORE('critical'), run_id: 9, computed_at: '2026-12-12T06:05:00+00:00', hard_rule_code: null,
    config: { version: 3, sha256: 'ab'.repeat(32), active: true },
    flags: [FLAG(1, 2, true, 'Asks for a card number'), FLAG(2, 5, true, 'Registered 5 days before the complaint'),
      FLAG(3, 9, false, 'Not on an allow list'), FLAG(4, 3, null, 'Could not be checked')],
  },
}
const SITE = {
  website: { name: 'kyc-update-labbank.test', status: 'previously_reported', addresses: 2, watching: null, campaign: { id: 4, code: 'CMP-2026-0004', status: 'open' } },
  addresses: [
    { id: 77, type: 'url', value: 'https://kyc-update-labbank.test/verify', status: 'previously_reported', records: 2, score: { ...SCORE('critical'), computed_at: '2026-12-12T06:05:00+00:00' }, visit: { outcome: 'success', at: '2026-12-12T06:00:00+00:00' } },
    { id: 79, type: 'domain', value: 'kyc-update-labbank.test', status: 'previously_reported', records: 1, score: null, visit: { outcome: null, at: null } },
  ],
  records: [
    { id: 41, ncrp_ack_no: 'SYNTHETIC-2026120100002', revision_id: 1002, address: { id: 77, value: 'https://kyc-update-labbank.test/verify' }, step: 'to_decide', state: 'under_review', created_at: '2026-12-12T05:36:00+00:00', batch_id: 7 },
    { id: 42, ncrp_ack_no: 'SYNTHETIC-2026120100003', revision_id: 1003, address: { id: 79, value: 'kyc-update-labbank.test' }, step: 'done', state: 'confirmed', created_at: '2026-12-12T05:36:00+00:00', batch_id: 7 },
  ],
  ai: { record_id: 41, website_types: [{ code: 'fake_banking_financial', confidence: '0.80' }], fraud_types: [{ code: 'upi', confidence: '0.60' }], at: '2026-12-12T06:07:00+00:00', model: 'thadam-roles', prompt_version: 'classify-x' },
  history: [
    { kind: 'decision', at: '2026-12-12T07:00:00+00:00', address_id: null, record_id: 42, value: 'accept', by: 'demo.analyst1', remark: 'SYNTHETIC remark' },
    { kind: 'visit', at: '2026-12-12T06:00:00+00:00', address_id: 77, record_id: null, value: 'success', by: null, remark: null },
    { kind: 'score', at: '2026-12-12T05:50:00+00:00', address_id: 77, record_id: null, value: 'high', by: '58.14', remark: null },
  ],
}
const LINKS = {
  website: 'kyc-update-labbank.test', links: [
    { type: 'payment_id', strength: 'strong', label_en: 'Same payment ID', label_ta: 'அதே பணம் அடையாளம்', other: { id: 80, name: 'festival-deals-shop.test' }, proof_here: { source: 'complaint', value: 'fastloan@labupi' }, proof_other: { source: 'complaint', value: 'fastloan@labupi' }, first_seen_at: '2026-12-12T06:00:00+00:00', last_seen_at: null },
    { type: 'same_ip', strength: 'weak', label_en: 'Same server address', label_ta: 'அதே சர்வர்', other: { id: 81, name: 'green-garden-tips.test' }, proof_here: { source: 'lookup', value: '10.231.203.80' }, proof_other: { source: 'lookup', value: '10.231.203.80' }, first_seen_at: '2026-12-12T06:00:00+00:00', last_seen_at: null },
  ],
}

function start(path: string, routes: Record<string, Reply>) {
  window.history.replaceState(null, '', path)
  serve(fetchMock, {
    'GET /api/v1/auth/me': [ME_ANALYST, 200], 'GET /api/v1/health': [HEALTHY, 200],
    'GET /api/v1/website-types': [{ website_types: [{ code: 'fake_banking_financial', label_ps: 'Fake Banking/Financial Website', label_ta: 'போலி வங்கி' }] }, 200],
    'GET /api/v1/fraud-types': [{ note: 'PLACEHOLDER', categories: [], fraud_types: [{ code: 'upi', label: 'UPI Related Frauds', label_ta: 'UPI', category: 'x' }] }, 200],
    'GET /api/v1/monitor/targets?website_id=79': [{ targets: [] }, 200],
    ...routes,
  })
  render(<App />)
}

describe('Websites list', () => {
  it('one row per website: risk in words, AI type marked, an unscored site never Low, the blacklist answer said', async () => {
    start('/websites', { 'GET /api/v1/websites?offset=0&limit=50': [LIST, 200] })
    const table = await screen.findByRole('table', { name: 'Websites named in complaints' })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(3)
    expect(within(rows[1]).getByRole('link', { name: 'kyc-update-labbank.test' }).getAttribute('href')).toBe('/websites/77')
    expect(within(rows[1]).getByText('3 addresses')).toBeTruthy()
    expect(within(rows[1]).getByText('SYNTHETIC Fake banking')).toBeTruthy()
    expect(within(table).getByRole('columnheader', { name: 'Likely type (AI)' })).toBeTruthy()
    expect(rows[1].textContent).not.toContain('%')
    expect(within(rows[2]).getByText('Not scored yet')).toBeTruthy()
    expect(within(rows[2]).queryByText('Low')).toBeNull()
    expect(within(rows[2]).getByText(/^Blacklist check: /)).toBeTruthy()
    expect(screen.getByText('2 websites')).toBeTruthy()
  })

  it('filters go to the server and stay in the address; a view can be saved and opened again', async () => {
    start('/websites', {
      'GET /api/v1/websites?offset=0&limit=50': [LIST, 200],
      'GET /api/v1/websites?level=critical&offset=0&limit=50': [{ ...LIST, total: 1, websites: [LIST.websites[0]] }, 200],
    })
    await screen.findByRole('table', { name: 'Websites named in complaints' })
    await userEvent.selectOptions(screen.getByLabelText('Risk level'), 'critical')
    expect(window.location.search).toBe('?level=critical')
    expect(await screen.findByText('1 website')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Save this view' }))
    await userEvent.type(screen.getByLabelText('Name of the view'), 'Critical only')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    const link = screen.getByRole('link', { name: 'Critical only' })
    expect(link.getAttribute('href')).toBe('/websites?level=critical')
    expect(JSON.parse(localStorage.getItem('thadam.views.websites')!)).toEqual([{ name: 'Critical only', query: 'level=critical' }])
  })
})

describe('Website profile', () => {
  const routes = {
    'GET /api/v1/websites/77': [SITE, 200] as Reply,
    'GET /api/v1/websites/77/score': [FULL_SCORE, 200] as Reply,
    'GET /api/v1/websites/77/links': [LINKS, 200] as Reply,
    'GET /api/v1/websites/77/captures': [{ captures: [] }, 200] as Reply,
  }

  it('summary: the found red flags heaviest first in the rules\' words, AI suggestion marked, no decision controls', async () => {
    const twice = { ...LINKS, links: [...LINKS.links, { ...LINKS.links[0], type: 'contact', label_en: 'Same contact' }] }
    start('/websites/77', { ...routes, 'GET /api/v1/websites/77/links': [twice, 200] })
    const story = await screen.findByRole('region', { name: 'Story at a glance' }).catch(() => null)
    const heading = await screen.findByRole('heading', { name: 'Story at a glance' })
    const box = story ?? heading.closest('section')!
    const lines = await within(box as HTMLElement).findAllByRole('listitem')
    expect(lines[0].textContent).toContain('Registered 5 days before the complaint')     // weight 5 before weight 2
    expect(lines[1].textContent).toContain('Asks for a card number')
    expect(box.textContent).not.toContain('Not on an allow list')                        // not found: not in the story
    expect(box.textContent).not.toContain('Could not be checked')                        // unknown: not in the story
    expect(box.textContent).toContain('Strongly linked to 1 other website: festival-deals-shop.test')   // two links, one site
    expect(screen.getByText(/Named in 2 complaints:/)).toBeTruthy()
    const named = screen.getByRole('link', { name: 'SYNTHETIC-2026120100002' })
    expect(named.getAttribute('href')).toBe('/complaints/1002')
    expect(named.closest('li')!.textContent).toContain('To decide')
    expect(screen.getByText('Suggested website type')).toBeTruthy()
    expect(screen.getByText(/Fake Banking\/Financial Website/)).toBeTruthy()
    expect(screen.getByText('Suggestion only. Officers decide on the page of each complaint.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /save decision/i })).toBeNull()
    expect(screen.queryByRole('radio')).toBeNull()
    expect(screen.getByRole('link', { name: 'Part of linked scam CMP-2026-0004' }).getAttribute('href')).toBe('/campaigns?id=4')
  })

  it('the address picker chooses which address the per-address tabs show', async () => {
    start('/websites/77', { ...routes, 'GET /api/v1/websites/79/score': [{ score: null }, 200], 'GET /api/v1/websites/79/links': [LINKS, 200], 'GET /api/v1/websites/79/captures': [{ captures: [] }, 200] })
    await screen.findByRole('heading', { name: 'Story at a glance' })
    await userEvent.selectOptions(screen.getByLabelText('Address shown'), '79')
    expect(window.location.search).toBe('?a=79')
    expect(await screen.findByText('Not scored yet.')).toBeTruthy()
    expect(screen.getByText('Through its web address')).toBeTruthy()
  })

  it('links: weak links hidden until asked; the picture says the same in words', async () => {
    start('/websites/77?tab=links', routes)
    const table = await screen.findByRole('table', { name: 'Links of kyc-update-labbank.test' })
    expect(within(table).getByText('festival-deals-shop.test')).toBeTruthy()
    expect(within(table).queryByText('green-garden-tips.test')).toBeNull()
    expect(screen.getByText('1 weak link hidden.')).toBeTruthy()
    await userEvent.click(screen.getByLabelText('Show weak links'))
    expect(await within(table).findByText('green-garden-tips.test')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Picture' }))
    expect(await screen.findByText('2 linked websites, 1 by a strong link.')).toBeTruthy()
  })

  it('complaints and history', async () => {
    start('/websites/77?tab=complaints', routes)
    const table = await screen.findByRole('table', { name: 'Complaints that named this website' })
    expect(within(table).getByRole('link', { name: 'SYNTHETIC-2026120100002' }).getAttribute('href')).toBe('/complaints/1002')
    expect(screen.getAllByRole('link', { name: 'SYNTHETIC-2026120100002' })).toHaveLength(1)   // one line per complaint
    await userEvent.click(screen.getByRole('button', { name: 'History' }))
    const hist = await screen.findByRole('heading', { name: 'History' })
    const rows = within(within(hist.closest('section')!).getByRole('table')).getAllByRole('row')
    const cells = (i: number) => within(rows[i]).getAllByRole(i ? 'cell' : 'columnheader').map((c) => c.textContent)
    expect(cells(0)).toEqual(['Date and time', 'Event', 'Result', 'Address or complaint', 'Officer'])
    expect(cells(1).slice(1)).toEqual(['Decision', expect.stringContaining('SYNTHETIC remark'), 'SYNTHETIC-2026120100003', 'demo.analyst1'])
    expect(cells(2).slice(1)).toEqual(['Visit', expect.any(String), 'https://kyc-update-labbank.test/verify', '–'])
    // A score's percentage belongs to the result, never under Officer.
    expect(cells(3).slice(1)).toEqual(['Score', 'High (58.14%)', 'https://kyc-update-labbank.test/verify', '–'])
  })

  it('a refused or missing website says so', async () => {
    start('/websites/555', {})
    expect(await screen.findByRole('alert')).toBeTruthy()
  })
})

describe('Identifiers', () => {
  const IDS = {
    total: 2, offset: 0, limit: 50, types: [{ type: 'upi_vpa', count: 1 }, { type: 'phone', count: 1 }],
    indicators: [
      { id: 901, type: 'upi_vpa', value: 'fastloan@labupi', display: 'fastloan@labupi', first_seen_at: null, last_seen_at: '2026-12-12T05:36:00+00:00', complaints: 4, sightings: 5, status: 'previously_reported' },
      { id: 902, type: 'phone', value: '+919000012001', display: '9000012001', first_seen_at: null, last_seen_at: '2026-12-12T05:36:00+00:00', complaints: 1, sightings: 1, status: 'new' },
    ],
  }
  it('lists identifiers with complaint counts; repeated-only is a server filter', async () => {
    start('/identifiers', {
      'GET /api/v1/indicators?sort=complaints&offset=0&limit=50': [IDS, 200],
      'GET /api/v1/indicators?repeated=true&sort=complaints&offset=0&limit=50': [{ ...IDS, total: 1, indicators: [IDS.indicators[0]] }, 200],
    })
    const table = await screen.findByRole('table', { name: 'Scam details found in complaints' })
    expect(within(table).getByRole('link', { name: 'fastloan@labupi' }).getAttribute('href')).toBe('/identifiers/901')
    expect(within(table).getByRole('link', { name: '+919000012001' })).toBeTruthy()     // the normalised value is the link
    expect(within(table).getByText('9000012001')).toBeTruthy()                           // the written form only as a note
    await userEvent.click(screen.getByLabelText('Only those in more than one complaint'))
    expect(await screen.findByText('1 scam detail')).toBeTruthy()
    expect(window.location.search).toBe('?repeated=1')
  })

  it('the kinds are check boxes in a card behind the Filter button; several can be ticked', async () => {
    const upi = { ...IDS, total: 1, indicators: [IDS.indicators[0]] }
    start('/identifiers', {
      'GET /api/v1/indicators?sort=complaints&offset=0&limit=50': [IDS, 200],
      'GET /api/v1/indicators?type=upi_vpa%2Cphone&sort=complaints&offset=0&limit=50': [IDS, 200],
      'GET /api/v1/indicators?type=upi_vpa&sort=complaints&offset=0&limit=50': [upi, 200],
    })
    await screen.findByRole('table', { name: 'Scam details found in complaints' })
    expect(screen.queryByRole('checkbox', { name: /^UPI ID/ })).toBeNull()                // no kinds on the page itself
    await userEvent.click(screen.getByRole('button', { name: 'Filter' }))
    const card = screen.getByRole('dialog', { name: 'Kinds of scam detail' })
    await userEvent.click(within(card).getByRole('checkbox', { name: /^UPI ID/ }))
    await userEvent.click(within(card).getByRole('checkbox', { name: /^Phone number/ }))
    expect(window.location.search).toBe('')                                                // nothing changes before Show
    await userEvent.click(within(card).getByRole('button', { name: 'Show' }))
    expect(window.location.search).toBe('?type=upi_vpa%2Cphone')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('button', { name: 'Filter (2)' })).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Remove filter: Phone number' }))
    expect(window.location.search).toBe('?type=upi_vpa')
    expect(await screen.findByText('1 scam detail')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Filter (1)' }))
    expect((screen.getByRole('checkbox', { name: /^UPI ID/ }) as HTMLInputElement).checked).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: 'Clear all' }))
    expect(window.location.search).toBe('')
  })

  it('one identifier: every complaint and how it was found', async () => {
    start('/identifiers/901', {
      'GET /api/v1/indicators/901/sightings?offset=0&limit=50': [{
        indicator: { id: 901, type: 'upi_vpa', value: 'fastloan@labupi', display: 'fastloan@labupi' }, total: 2, offset: 0, limit: 50,
        sightings: [
          { id: 1, ncrp_ack_no: 'SYNTHETIC-2026120100002', revision_id: 1002, source_field: 'narrative', extractor: 'regex', rule: 'upi', rules_version: 'x', role: 'payment_destination', found_at: '2026-12-12T05:36:00+00:00', batch_id: 7, officer: null },
          { id: 2, ncrp_ack_no: 'SYNTHETIC-2026120100003', revision_id: 1003, source_field: 'suspect_upi_id', extractor: 'structured_field', rule: null, rules_version: 'x', role: 'payment_destination', found_at: '2026-12-12T05:36:00+00:00', batch_id: 7, officer: { action: 'reject', at: '2026-12-12T06:00:00+00:00', by: 'SYNTHETIC Analyst One' } },
        ],
      }, 200],
    })
    const table = await screen.findByRole('table', { name: 'Complaints that name it' })
    const rows = within(table).getAllByRole('row')
    expect(rows[1].textContent).toContain('Text, rules')
    expect(rows[2].textContent).toContain('Form field')
    expect(rows[2].textContent).toContain('Rejected')
    expect(within(rows[1]).getByRole('link', { name: 'SYNTHETIC-2026120100002' }).getAttribute('href')).toBe('/complaints/1002')
    expect(screen.queryByRole('link', { name: 'Open the website profile' })).toBeNull()   // a UPI ID is not a website
  })
})

describe('Look-alike side by side', () => {
  it('lines the two names up letter by letter and marks only what differs', () => {
    const cells = align('labbank.test', '1abbank.test')
    expect(cells).toHaveLength(12)
    expect(cells.filter((c) => !c.same)).toEqual([{ a: 'l', b: '1', same: false }])
    const gap = align('labbank.test', 'labbbank.test')
    expect(gap.filter((c) => !c.same)).toHaveLength(1)
    expect(gap.some((c) => c.a === '·')).toBe(true)
  })
})
