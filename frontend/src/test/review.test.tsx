// Stage 6 (DECISIONS C58, Stage 2 design S10-S13, S15): review queue tabs, the review workspace (position in the list,
// keys, attached evidence, flag remarks, Act panel), notice steps, the Evidence list and the Notices list.
// Every website, complaint, person and file here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import NoticesPage from '../pages/NoticesPage'
import { HEALTHY, ME_ADMIN, ME_ANALYST, ME_AUDITOR, ME_REVIEWER, jsonResponse, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const AT = '2026-12-15T06:00:00+00:00'
const SITE = 'https://quickprofit-trade.test/join'
const Q = (rest = '') => `GET /api/v1/records?step=to_decide&sort=risk&offset=0&limit=50${rest}`
const score = { level: 'high', red_flag_pct: '62.50', pct_label: '62.5%', coverage_pct: '40.00', red_flags: 3, evaluated_criteria: 9, applicable_criteria: 27 }
const row = (id: number, extra: Record<string, unknown> = {}) => ({
  id, ncrp_ack_no: `SYNTHETIC-20261213${id}`, website: { id: 100 + id, type: 'url', value: id === 1 ? SITE : `site${id}.test` },
  batch_id: 7, created_at: AT, step: 'to_decide', returned: false, state: 'under_review', website_type: null, score, status: 'new', ...extra,
})
const COUNTS = { to_decide: 3, to_approve: 1, done: 2, all: 6, returned: 1, further: 0 }
const list = (records: unknown[], counts: Record<string, number> = COUNTS) => ({ counts, records, offset: 0, limit: 50 })
const TYPE = { code: 'fake_investment_trading', label_ps: 'Fake investment/trading website', label_ta: 'போலி முதலீட்டு இணையதளம்' }
const record = (id: number, extra: Record<string, unknown> = {}) => ({
  id, created_at: AT, complaint: { id: 9, ncrp_ack_no: `SYNTHETIC-20261213${id}`, revision_id: 7, synthetic: true },
  website: { id: 100 + id, type: 'url', value: id === 1 ? SITE : `site${id}.test` }, other_websites: [], state: 'under_review',
  website_type: null, fraud_type: null, approval: { state: 'none' }, proposal: null, decisions: [], approvals: [], ...extra,
})
const decision = (id: number, extra: Record<string, unknown> = {}) => ({
  id, action: 'select_other_category', state: 'modified', website_type: TYPE.code, fraud_type: null, remarks: null,
  evidence: [], by: 'demo.analyst1', by_role: 'analyst', at: AT, ...extra,
})
const approved = (id: number) => record(id, {
  state: 'modified', website_type: TYPE, approval: { state: 'approved', by: 'demo.reviewer1', at: AT, remark: null },
  decisions: [decision(1)], approvals: [{ id: 1, decision: 'approved', decision_id: 1, remark: null, by: 'demo.reviewer1', at: AT }],
})
const flag = (code: string, result: boolean | null, extra: Record<string, unknown> = {}) => ({
  id: 500 + Number(code.slice(1)), rule_code: code, title_en: `Rule ${code}`, title_ta: `விதி ${code}`, ps_reference: 'i.1',
  family: 'domain', weight: 6, applicable: true, result, reason_en: `Reason for ${code}`, reason_ta: `காரணம் ${code}`,
  evidence: null, human: null, ...extra,
})

/** Everything one case view asks for, for record `id`. */
const caseRoutes = (id: number, rec: unknown = record(id)): Record<string, Reply> => ({
  [`GET /api/v1/records/${id}`]: [{ record: rec }, 200],
  [`GET /api/v1/records/${id}/suggestion`]: [{ suggestion: null, requested: false }, 200],
  [`GET /api/v1/websites/${100 + id}/score`]: [{ score: {
    ...score, run_id: 5, computed_at: AT, hard_rule_code: null, config: { version: 1, sha256: 'a'.repeat(64), active: true },
    flags: [flag('D01', true, { human: { state: 'confirmed', by: 'demo.analyst2', at: AT, remark: 'SYNTHETIC seen on the page', current: true } }), flag('D02', true)],
  } }, 200],
  [`GET /api/v1/indicators/${100 + id}/correlation`]: [{ status: { primary: 'new', secondary: [], facts: [] },
    reports: { complaints: 1, batches: 1, first: AT, last: AT }, lookalikes: [] }, 200],
  'GET /api/v1/website-types': [{ website_types: [TYPE] }, 200],
  'GET /api/v1/fraud-types': [{ note: 'PLACEHOLDER', categories: [], fraud_types: [] }, 200],
})

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/queue')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const calls = (method: string, path: string) =>
  fetchMock.mock.calls.filter((c) => c[0] === path && (c[1]?.method ?? 'GET') === method)
const bodyOf = (method: string, path: string) => JSON.parse(String(calls(method, path).at(-1)?.[1]?.body))
const open = (path: string, routes: Record<string, Reply>, me: unknown = ME_ANALYST) => {
  window.history.replaceState(null, '', path)
  serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], ...routes })
  render(<App />)
}

describe('Review queue (S10)', () => {
  it('has six lists with their counts; Returned and Further examination ask the server for those lists', async () => {
    open('/queue', {
      [Q()]: [list([row(1)]), 200],
      'GET /api/v1/records?step=returned&sort=risk&offset=0&limit=50': [list([row(3, { returned: true, state: 'modified', website_type: TYPE })]), 200],
      'GET /api/v1/records?step=further&sort=risk&offset=0&limit=50': [list([]), 200],
    })
    await screen.findByText(SITE)
    const tabs = within(screen.getByRole('group', { name: 'What is waiting' })).getAllByRole('button').map((b) => b.textContent)
    expect(tabs).toEqual(['To decide (3)', 'To approve (1)', 'Returned (1)', 'Further examination (0)', 'Approved (2)', 'All (6)'])
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Returned (1)' }))
    expect(await screen.findByText('Returned by the Reviewer')).toBeTruthy()
    expect(window.location.search).toBe('?step=returned')
    await user.click(screen.getByRole('button', { name: 'Further examination (0)' }))
    expect(await screen.findByText('No case is waiting for further examination.')).toBeTruthy()
  })

  it('keeps the list in the address, so a reload asks the same question, and filters by daily file', async () => {
    const wanted = 'GET /api/v1/records?step=to_approve&sort=newest&offset=0&limit=50&level=high&batch_id=7'
    open('/queue?step=to_approve&level=high&sort=newest', {
      'GET /api/v1/records?step=to_approve&sort=newest&offset=0&limit=50&level=high': [list([row(1)]), 200],
      [wanted]: [list([row(1)]), 200],
    })
    await screen.findByText(SITE)
    expect((screen.getByLabelText('Risk level') as HTMLSelectElement).value).toBe('high')
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Daily file number'), '7x{Enter}')     // digits only
    expect(await screen.findByText('Showing only daily file 7.')).toBeTruthy()
    await waitFor(() => expect(calls('GET', wanted.slice(4)).length).toBe(1))
    expect(screen.getByText(/file 7/, { selector: 'div' })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Download CSV' }).getAttribute('href')).toBe('/api/v1/output-records.csv?step=to_approve&level=high&batch_id=7')
  })

  it('an older server without the two new counts still shows its lists', async () => {
    open('/queue', { [Q()]: [list([row(1)], { to_decide: 1, to_approve: 0, done: 0, all: 1 }), 200] })
    await screen.findByText(SITE)
    expect(screen.getByRole('button', { name: 'Returned' })).toBeTruthy()
  })

  it('J and K move between rows, never while typing', async () => {
    open('/queue', { [Q()]: [list([row(1), row(2), row(3)]), 200] })
    await screen.findByText(SITE)
    const user = userEvent.setup()
    const links = screen.getAllByRole('link', { name: /^Open case:/ })
    await user.keyboard('j')
    expect(document.activeElement).toBe(links[0])
    await user.keyboard('jj')
    expect(document.activeElement).toBe(links[2])
    await user.keyboard('k')
    expect(document.activeElement).toBe(links[1])
    await user.click(screen.getByLabelText('Website or acknowledgement number'))
    await user.keyboard('j')
    expect(document.activeElement).toBe(screen.getByLabelText('Website or acknowledgement number'))
  })
})

/** The place in the list ("Case 2 of 3") is shown only for a case opened from that list. */
async function fromList(id: number, routes: Record<string, Reply>) {
  open('/queue', routes)
  await userEvent.click((await screen.findAllByRole('link', { name: /Open/ })).find((a) => a.getAttribute('href') === `/case/${id}`)!)
}

describe('Review workspace (S11)', () => {
  const three = { [Q()]: [list([row(1), row(2), row(3)]), 200] as Reply }

  it('says where the case is in the list and steps through it with buttons and J / K', async () => {
    await fromList(2, { ...three, ...caseRoutes(2), ...caseRoutes(1), ...caseRoutes(3) })
    await screen.findByRole('heading', { level: 1, name: 'site2.test' })
    expect(await screen.findByText('Case 2 of 3 in “To decide”')).toBeTruthy()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /^Next/ }))
    expect(window.location.pathname).toBe('/case/3')
    expect(await screen.findByText('Case 3 of 3 in “To decide”')).toBeTruthy()
    expect((screen.getByRole('button', { name: /^Next/ }) as HTMLButtonElement).disabled).toBe(true)
    await user.keyboard('k')
    expect(window.location.pathname).toBe('/case/2')
    await screen.findByRole('heading', { level: 1, name: 'site2.test' })
    await user.keyboard('kj')
    await waitFor(() => expect(window.location.pathname).toBe('/case/2'))
  })

  it('steps from the last case of a page to the first of the next page, and back', async () => {
    const many = Array.from({ length: 50 }, (_, i) => row(i + 1))
    const counts = { ...COUNTS, to_decide: 52 }
    open('/queue', { [Q()]: [list(many, counts), 200],
      'GET /api/v1/records?step=to_decide&sort=risk&offset=50&limit=50': [list([row(51), row(52)], counts), 200],
      ...caseRoutes(50), ...caseRoutes(51) })
    const user = userEvent.setup()
    await user.click((await screen.findAllByRole('link', { name: /Open/ })).find((a) => a.getAttribute('href') === '/case/50')!)
    expect(await screen.findByText('Case 50 of 52 in “To decide”')).toBeTruthy()
    const next = screen.getByRole('button', { name: /^Next/ }) as HTMLButtonElement
    await waitFor(() => expect(next.disabled).toBe(false))
    await user.click(next)
    expect(window.location.pathname).toBe('/case/51')
    expect(await screen.findByText('Case 51 of 52 in “To decide”')).toBeTruthy()
    await waitFor(() => expect((screen.getByRole('button', { name: /^Previous/ }) as HTMLButtonElement).disabled).toBe(false))
    await user.keyboard('k')
    expect(window.location.pathname).toBe('/case/50')
    expect(await screen.findByText('Case 50 of 52 in “To decide”')).toBeTruthy()
  })

  it('G then a letter opens a tab, the tab is kept in the address, and ? lists the keys', async () => {
    open('/case/1', { ...three, ...caseRoutes(1), 'GET /api/v1/websites/101/payment': [{ detail: 'x' }, 500] })
    await screen.findByRole('table', { name: 'Red flags' })
    const user = userEvent.setup()
    await user.keyboard('gp')
    expect(window.location.search).toBe('?tab=payment')
    expect(screen.getByRole('button', { name: 'Payment' }).getAttribute('aria-pressed')).toBe('true')
    await user.keyboard('?')
    const keys = screen.getByRole('region', { name: 'Keyboard keys' })
    expect(within(keys).getByText('Save the decision and open the next case')).toBeTruthy()
    await user.click(within(keys).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('region', { name: 'Keyboard keys' })).toBeNull()
  })

  it('a number picks a decision; Ctrl+Enter saves it and opens the next case', async () => {
    await fromList(1, { ...three, ...caseRoutes(1), ...caseRoutes(2),
      'POST /api/v1/records/1/decisions': [{ decision_id: 3, state: 'needs_examination' }, 201] })
    await screen.findByRole('table', { name: 'Red flags' })
    await screen.findByText('Case 1 of 3 in “To decide”')
    const user = userEvent.setup()
    await user.keyboard('5')
    expect((screen.getByRole('radio', { name: 'Requires further examination' }) as HTMLInputElement).checked).toBe(true)
    await user.keyboard('1') // "Accept" needs an AI proposal; without one the key does nothing
    expect((screen.getByRole('radio', { name: 'Requires further examination' }) as HTMLInputElement).checked).toBe(true)
    await user.type(screen.getByLabelText('Remarks'), 'SYNTHETIC payment page to check{Control>}{Enter}{/Control}')
    await waitFor(() => expect(window.location.pathname).toBe('/case/2'))
    expect(bodyOf('POST', '/api/v1/records/1/decisions')).toEqual({ action: 'requires_further_examination', remarks: 'SYNTHETIC payment page to check' })
  })

  it('attaches evidence files: stored first, then named by SHA-256 in the decision; a refused file says why', async () => {
    const sha = 'c'.repeat(64)
    let uploads = 0
    open('/case/1', { ...caseRoutes(1),
      'POST /api/v1/evidence-files': (init?: RequestInit) => {
        uploads += 1
        const name = new Headers(init?.headers).get('X-File-Name')
        return name === 'SYNTHETIC%20call%20screenshot.png'
          ? jsonResponse({ sha256: sha, mime: 'image/png', size: 1234 }, 201)
          : jsonResponse({ detail: 'only_png_jpeg_or_pdf' }, 415)
      },
      'POST /api/v1/records/1/decisions': [{ decision_id: 3, state: 'under_review' }, 201] })
    await screen.findByRole('table', { name: 'Red flags' })
    const user = userEvent.setup({ applyAccept: false })
    const input = screen.getByLabelText('Supporting evidence (PNG, JPEG or PDF)')
    await user.upload(input, new File(['x'], 'SYNTHETIC call screenshot.png', { type: 'image/png' }))
    const attached = await screen.findByRole('list', { name: 'Attached files' })
    expect(within(attached).getByText('SYNTHETIC call screenshot.png')).toBeTruthy()
    expect(within(attached).getByText(sha)).toBeTruthy() // the full value is there for screen readers
    await user.upload(input, new File(['x'], 'notes.txt', { type: 'text/plain' }))
    expect((await screen.findByRole('alert')).textContent).toBe('notes.txt: Only PNG, JPEG or PDF files can be attached.')
    expect(uploads).toBe(2)
    await user.click(screen.getByRole('radio', { name: 'Add the attached files only (the decision stays as it is)' }))
    await user.click(screen.getByRole('button', { name: 'Save decision' }))
    await waitFor(() => expect(bodyOf('POST', '/api/v1/records/1/decisions')).toEqual({ action: 'record_evidence', evidence: [sha] }))
  })

  it('a remark goes with a flag check, and a saved remark is shown', async () => {
    open('/case/1', { ...caseRoutes(1), 'POST /api/v1/flags/502/confirmation': [{ confirmation_id: 9 }, 201] })
    await screen.findByRole('table', { name: 'Red flags' })
    expect(screen.getByText('Remark: SYNTHETIC seen on the page')).toBeTruthy()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Add a remark: Rule D02' }))
    await user.type(screen.getByLabelText('Remark (sent with Confirm or Reject)'), 'SYNTHETIC registrar record checked')
    await user.click(screen.getByRole('button', { name: 'Reject: Rule D02' }))
    await waitFor(() => expect(bodyOf('POST', '/api/v1/flags/502/confirmation'))
      .toEqual({ state: 'rejected', remark: 'SYNTHETIC registrar record checked' }))
  })

  it('the Act panel offers notice steps only after a second person approved, and says why before', async () => {
    open('/case/1', caseRoutes(1))
    await screen.findByRole('table', { name: 'Red flags' })
    const act = screen.getByRole('region', { name: 'Act' })
    expect(within(act).getByText(/needs a decision by an officer, then approval by a different Reviewer/)).toBeTruthy()
    expect(within(act).queryByRole('button', { name: 'Notice steps' })).toBeNull()
    cleanup()
    fetchMock.mockReset()
    open('/case/1', { ...caseRoutes(1, approved(1)), 'GET /api/v1/records/1/evidence-bundles': [{ bundles: [] }, 200],
      'GET /api/v1/notices?record_id=1': [{ notices: [] }, 200] })
    await screen.findByRole('table', { name: 'Red flags' })
    const ready = screen.getByRole('region', { name: 'Act' })
    expect(within(ready).getByText(/approved by a second person/)).toBeTruthy()
    await userEvent.setup().click(within(ready).getByRole('button', { name: 'Notice steps' }))
    expect(window.location.search).toBe('?tab=evidence')
    expect(await screen.findByRole('list', { name: 'Steps for a draft notice' })).toBeTruthy()
  })
})

describe('Notice steps (S12)', () => {
  it('shows the six steps, checks what goes in, then writes the draft', async () => {
    let notices: unknown[] = []
    open('/case/1?tab=evidence', { ...caseRoutes(1, approved(1)),
      'GET /api/v1/records/1/evidence-bundles': [{ bundles: [] }, 200],
      'GET /api/v1/notices?record_id=1': () => jsonResponse({ notices }),
      'GET /api/v1/notices/prepare?record_id=1': [{ template: { code: 'financial', version: 1, subject_en: 'SYNTHETIC subject', subject_ta: 'x' },
        category: { code: TYPE.code, label_ps: TYPE.label_ps, label_ta: TYPE.label_ta },
        suggested_addressees: [{ role: 'registrar', name: 'Lab Registrar One', email: 'abuse@lab-registrar-one.test' }],
        configured_provisions: null, label: 'PLACEHOLDER' }, 200],
      'POST /api/v1/notices': () => {
        notices = [{ id: 4, ref_no: 'THADAM-DRAFT-2026-000004', created_at: AT, created_by: 'demo.analyst1', state: 'awaiting_approval' }]
        return jsonResponse({ id: 4, ref_no: 'THADAM-DRAFT-2026-000004', state: 'preparing' }, 201)
      } })
    const steps = await screen.findByRole('list', { name: 'Steps for a draft notice' })
    const items = within(steps).getAllByRole('listitem')
    expect(items.map((li) => li.querySelector('b')?.textContent)).toEqual(['1. Decision approved by a second person', '2. Evidence sealed',
      '3. Details', '4. Check', '5. Approval by a third person', '6. Files'])
    expect(items[0].textContent).toContain('(done)')
    expect(items[0].textContent).toContain('Approved by demo.reviewer1')
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Prepare a draft notice' }))
    await user.click(await screen.findByRole('button', { name: 'Use this' }))
    await user.type(screen.getByLabelText('Authorised officer'), 'SYNTHETIC Officer')
    await user.type(screen.getByLabelText('Rank'), 'SYNTHETIC Rank')
    await user.type(screen.getByLabelText('Authorisation order number'), 'SYN/1')
    await user.type(screen.getByLabelText('Authorisation order date'), '2026-12-01')
    await user.type(screen.getByLabelText('Legal provisions'), 'SYNTHETIC provision')
    await user.click(screen.getByRole('button', { name: 'Next: check what goes in' }))
    const check = screen.getByRole('region', { name: 'Check what goes into the draft' })
    expect(within(check).getByText('Fake investment/trading website')).toBeTruthy()
    expect(within(check).getByText('SYNTHETIC-202612131 · https://quickprofit-trade.test/join')).toBeTruthy()
    expect(within(check).getByText(/financial v1 · PLACEHOLDER - NOT THE OFFICIAL SCHEMA/)).toBeTruthy()
    expect(calls('POST', '/api/v1/notices')).toEqual([])
    await user.click(within(check).getByRole('button', { name: 'Back to the details' }))
    expect((screen.getByLabelText('Rank') as HTMLInputElement).value).toBe('SYNTHETIC Rank') // nothing typed is lost
    await user.click(screen.getByRole('button', { name: 'Next: check what goes in' }))
    await user.click(screen.getByRole('button', { name: 'Write the draft' }))
    expect(await screen.findByText('THADAM-DRAFT-2026-000004')).toBeTruthy()
    expect(bodyOf('POST', '/api/v1/notices').provisions).toBe('SYNTHETIC provision')
    const after = within(screen.getByRole('list', { name: 'Steps for a draft notice' })).getAllByRole('listitem')
    expect(after[4].textContent).toContain('(now)')
    expect(screen.getByText(/Waiting for a Reviewer who did not write this notice/)).toBeTruthy()
  })

  it('before approval the steps say what is missing and the server reason is shown', async () => {
    open('/case/1?tab=evidence', { ...caseRoutes(1), 'GET /api/v1/records/1/evidence-bundles': [{ bundles: [] }, 200],
      'GET /api/v1/notices?record_id=1': [{ notices: [] }, 200],
      'GET /api/v1/notices/prepare?record_id=1': [{ detail: 'record_not_confirmed' }, 409] })
    const steps = await screen.findByRole('list', { name: 'Steps for a draft notice' })
    expect(within(steps).getAllByRole('listitem')[0].textContent).toContain('(not possible yet)')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Prepare a draft notice' }))
    expect((await screen.findByRole('alert')).textContent).toBeTruthy()
    expect(calls('POST', '/api/v1/notices')).toEqual([])
  })
})

describe('Evidence (S13)', () => {
  const BUNDLES = (find = '') => `GET /api/v1/evidence-bundles?offset=0&limit=50${find}`
  const B = (id: number, extra: Record<string, unknown> = {}) => ({
    id, record_id: 1, ncrp_ack_no: 'SYNTHETIC-202612131', website: SITE, manifest_sha256: String(id).repeat(64).slice(0, 64),
    has_wacz: true, created_by: 'demo.analyst1', created_at: AT, synthetic: true, notice: null, ...extra,
  })

  it('lists every sealed bundle with its case; the website is text; a seal check names a changed file', async () => {
    open('/evidence', {
      [BUNDLES()]: [{ total: 2, offset: 0, limit: 50, bundles: [B(4, { notice: { id: 2, ref_no: 'THADAM-DRAFT-2026-000002' } }), B(3)] }, 200],
      'POST /api/v1/evidence-bundles/3/verify': [{ valid: false, files_checked: 4, problems: [{ file: 'files/screenshot.png', problem: 'was changed' }] }, 200],
    })
    const table = await screen.findByRole('table', { name: 'Sealed evidence bundles' })
    expect(screen.getByText('2 bundles')).toBeTruthy()
    expect(within(table).getByText('THADAM-DRAFT-2026-000002')).toBeTruthy()
    expect(within(table).getAllByRole('link', { name: 'Case SYNTHETIC-202612131' })[0].getAttribute('href')).toBe('/case/1')
    for (const a of within(table).getAllByRole('link')) expect(a.getAttribute('href')).not.toContain('quickprofit')
    expect(within(table).getByRole('link', { name: 'Download bundle 3 as ZIP' }).getAttribute('href')).toBe('/api/v1/evidence-bundles/3/download')
    await userEvent.setup().click(within(table).getByRole('button', { name: 'Check the seal of bundle 3' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('FAILED')
    expect(alert.textContent).toContain('files/screenshot.png')
  })

  it('searches through the address; an Auditor may read it, an Admin may not', async () => {
    open('/evidence?find=quickprofit', { [BUNDLES('&find=quickprofit')]: [{ total: 0, offset: 0, limit: 50, bundles: [] }, 200] }, ME_AUDITOR)
    expect(await screen.findByText('No bundle matches this search.')).toBeTruthy()
    cleanup()
    fetchMock.mockReset()
    open('/evidence', {}, ME_ADMIN)
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(fetchMock.mock.calls.some((c) => String(c[0]).startsWith('/api/v1/evidence-bundles'))).toBe(false)
  })

  it('a failed list is an error, never "no bundles"', async () => {
    open('/evidence', { [BUNDLES()]: [{ detail: 'x' }, 500] }, ME_REVIEWER)
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.queryByText(/No bundle has been sealed yet/)).toBeNull()
  })
})

describe('Notices (S15)', () => {
  it('says how many drafts wait for a third person, and keeps the state filter in the address', async () => {
    window.history.replaceState(null, '', '/notices')
    serve(fetchMock, { 'GET /api/v1/notices': [{ notices: [
      { id: 2, ref_no: 'THADAM-DRAFT-2026-000002', created_at: AT, created_by: 'demo.analyst1', template: 'financial', state: 'awaiting_approval', records: [{ record_id: 7, bundle_id: 1, still_current: true }] },
      { id: 1, ref_no: 'THADAM-DRAFT-2026-000001', created_at: AT, created_by: 'demo.analyst1', template: 'financial', state: 'approved', records: [{ record_id: 6, bundle_id: 2, still_current: true }] }] }, 200] })
    render(<NoticesPage onOpenCase={() => undefined} onSessionEnded={() => undefined} />)
    expect(await screen.findByText('1 draft waits for approval by a third person.')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Show'), { target: { value: 'approved' } })
    expect(window.location.search).toBe('?state=approved')
    expect(within(screen.getByRole('table', { name: 'Draft notices' })).getAllByRole('row')).toHaveLength(2)
    fireEvent.change(screen.getByLabelText('Show'), { target: { value: 'failed' } })
    expect(screen.getByText('No notice in this state.')).toBeTruthy()
  })
})

describe('Tamil', () => {
  it('the new parts have no English left', async () => {
    await i18n.changeLanguage('ta')
    open('/case/1?tab=evidence', { ...caseRoutes(1, approved(1)), 'GET /api/v1/records/1/evidence-bundles': [{ bundles: [] }, 200],
      'GET /api/v1/notices?record_id=1': [{ notices: [] }, 200] })
    expect(await screen.findByRole('list', { name: 'வரைவு அறிவிப்புக்கான படிகள்' })).toBeTruthy()
    for (const english of ['Act', 'Notice steps', 'Seal evidence', 'Keyboard keys (?)', 'Supporting evidence (PNG, JPEG or PDF)', 'Details']) {
      expect(screen.queryByText(english)).toBeNull()
    }
  })
})
