// F15 Triage queue and Case view (wireframes 03 and 04). Every website, complaint and person here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { HEALTHY, ME_ADMIN, ME_ANALYST, ME_AUDITOR, ME_REVIEWER, jsonResponse, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const SITE = 'https://quickprofit-trade.test/join'
const QUEUE = 'GET /api/v1/records?step=to_decide&sort=risk&offset=0&limit=50'
const AT = '2026-12-15T06:00:00+00:00'

const score = (extra: Record<string, unknown> = {}) => ({
  level: 'high', red_flag_pct: '62.50', pct_label: '62.5%', coverage_pct: '40.00', red_flags: 3,
  evaluated_criteria: 9, applicable_criteria: 27, ...extra,
})
const row = (id: number, extra: Record<string, unknown> = {}) => ({
  id, ncrp_ack_no: `SYNTHETIC-20261213${id}`, website: { id: 100 + id, type: 'url', value: id === 1 ? SITE : `site${id}.test` },
  batch_id: 1, created_at: AT, step: 'to_decide', returned: false, state: 'under_review', website_type: null,
  score: score(), status: 'new', ...extra,
})
const queueBody = (records: unknown[], counts = { to_decide: records.length, to_approve: 0, done: 0, all: records.length }) =>
  ({ counts, records, offset: 0, limit: 50 })

const flag = (code: string, result: boolean | null, extra: Record<string, unknown> = {}) => ({
  id: 500 + Number(code.slice(1)), rule_code: code, title_en: `Rule ${code}`, title_ta: `விதி ${code}`, ps_reference: 'i.1',
  family: 'domain', weight: 6, applicable: true, result, reason_en: `Reason for ${code}`, reason_ta: `காரணம் ${code}`,
  evidence: [{ kind: 'domain', value: 'other.test' }], human: null, ...extra,
})
const TYPE = { code: 'fake_investment_trading', label_ps: 'Fake investment/trading website', label_ta: 'போலி முதலீட்டு இணையதளம்' }
const decision = (id: number, extra: Record<string, unknown> = {}) => ({
  id, action: 'select_other_category', state: 'modified', website_type: TYPE.code, fraud_type: null, remarks: null,
  evidence: [], by: 'demo.analyst1', by_role: 'analyst', at: AT, ...extra,
})
const record = (extra: Record<string, unknown> = {}) => ({
  id: 1, created_at: AT, complaint: { id: 9, ncrp_ack_no: 'SYNTHETIC-202612131', revision_id: 7, synthetic: true },
  website: { id: 101, type: 'url', value: SITE }, other_websites: [{ id: 2, value: 'site2.test' }], state: 'under_review',
  website_type: null, fraud_type: null, approval: { state: 'none' }, proposal: null, decisions: [], approvals: [], ...extra,
})
const decided = (extra: Record<string, unknown> = {}) =>
  record({ state: 'modified', website_type: TYPE, approval: { state: 'pending' }, decisions: [decision(1)], ...extra })

const CASE_ROUTES: Record<string, Reply> = {
  'GET /api/v1/records/1': [{ record: record() }, 200],
  'GET /api/v1/records/1/suggestion': [{ suggestion: null, requested: false }, 200],
  'GET /api/v1/websites/101/score': [{ score: {
    ...score(), run_id: 5, computed_at: AT, hard_rule_code: null, config: { version: 1, sha256: 'a'.repeat(64), active: true },
    flags: [flag('D01', true), flag('D02', false), flag('P01', null), flag('C01', null, { applicable: false })],
  } }, 200],
  'GET /api/v1/indicators/101/correlation': [{
    status: { primary: 'previously_reported', secondary: ['under_monitoring'], facts: [] },
    reports: { complaints: 2, batches: 2, first: AT, last: AT },
    lookalikes: [{ domain: 'quickprofit.test', method: 'edit_distance', score: 0.91, brand: null, direction: 'new' }],
  }, 200],
  'GET /api/v1/website-types': [{ website_types: [TYPE] }, 200],
  'GET /api/v1/fraud-types': [{ note: 'PLACEHOLDER', categories: [], fraud_types: [] }, 200],
}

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

const open = (routes: Record<string, Reply>, me: unknown = ME_ANALYST) => {
  serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], ...routes })
  render(<App />)
}
async function openCase(extra: Record<string, Reply> = {}, me: unknown = ME_ANALYST) {
  window.history.replaceState(null, '', '/case/1')
  open({ ...CASE_ROUTES, ...extra }, me)
  await screen.findByRole('heading', { level: 1, name: SITE })
  await screen.findByRole('table', { name: 'Red flags' })
}

describe('Triage queue', () => {
  it('lists the cases with the risk in words, what was known before and who acts next', async () => {
    open({ [QUEUE]: [queueBody([row(1), row(2, { score: null }), row(3, { returned: true, state: 'modified', website_type: TYPE,
      score: score({ level: null, red_flag_pct: null, pct_label: 'Not enough data' }), status: 'blacklisted' })],
    { to_decide: 3, to_approve: 4, done: 1, all: 8 }), 200] })
    const table = await screen.findByRole('table', { name: 'To decide' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(within(rows[0]).getByText('High')).toBeTruthy()
    expect(rows[0].textContent).not.toContain('%') // one label in a list; the numbers are on the case
    expect(within(rows[1]).getByText('Not scored yet')).toBeTruthy()
    expect(within(rows[2]).getByText('Not enough data')).toBeTruthy()
    expect(within(rows[2]).getByText('Blacklisted')).toBeTruthy()
    expect(within(rows[2]).getByText('Returned by the Reviewer')).toBeTruthy()
    expect(within(table).queryByText('Low')).toBeNull() // no score is never shown as low risk
    expect(screen.getByRole('button', { name: 'To approve (4)' })).toBeTruthy()
  })

  it('never turns a website address into a link', async () => {
    open({ [QUEUE]: [queueBody([row(1)]), 200] })
    await screen.findByText(SITE)
    for (const a of screen.getAllByRole('link')) expect(a.getAttribute('href')).not.toContain('quickprofit')
  })

  it('filters by step, level and text', async () => {
    const wanted = 'GET /api/v1/records?step=to_approve&sort=risk&offset=0&limit=50&level=high&find=quick'
    open({
      [QUEUE]: [queueBody([row(1)]), 200],
      'GET /api/v1/records?step=to_approve&sort=risk&offset=0&limit=50': [queueBody([row(1)]), 200],
      'GET /api/v1/records?step=to_approve&sort=risk&offset=0&limit=50&level=high': [queueBody([row(1)]), 200],
      [wanted]: [queueBody([]), 200],
    })
    const user = userEvent.setup()
    await screen.findByText(SITE)
    await user.click(screen.getByRole('button', { name: /To approve/ }))
    await user.selectOptions(screen.getByLabelText('Risk level'), 'high')
    await user.type(screen.getByLabelText('Website or acknowledgement number'), 'quick{Enter}')
    expect(await screen.findByText('No website matches this search.')).toBeTruthy()
    expect(calls('GET', wanted.slice(4)).length).toBe(1)
  })

  it('says when it is empty and when it could not be loaded', async () => {
    open({ [QUEUE]: [queueBody([]), 200] })
    expect(await screen.findByText(/Nothing is waiting for a decision/)).toBeTruthy()
    cleanup()
    open({ [QUEUE]: [{ detail: 'x' }, 500] })
    expect((await screen.findByRole('alert')).textContent).toContain('could not be loaded')
    expect(screen.queryByText(/Nothing is waiting/)).toBeNull()
  })

  it('an Auditor sees the queue, an Admin does not', async () => {
    open({ [QUEUE]: [queueBody([row(1)]), 200] }, ME_AUDITOR)
    expect(await screen.findByText(SITE)).toBeTruthy()
    cleanup()
    fetchMock.mockReset()
    open({}, ME_ADMIN)
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(calls('GET', QUEUE.slice(4))).toEqual([])
  })

  it('opens a case with the keyboard alone, and Back returns to the same list', async () => {
    open({ ...CASE_ROUTES, [QUEUE]: [queueBody([row(1)]), 200] })
    const user = userEvent.setup()
    const link = await screen.findByRole('link', { name: `Open case: ${SITE}` })
    for (let i = 0; i < 40 && document.activeElement !== link; i += 1) await user.tab()
    expect(document.activeElement).toBe(link)
    await user.keyboard('{Enter}')
    expect(await screen.findByRole('heading', { level: 1, name: SITE })).toBeTruthy()
    expect(window.location.pathname).toBe('/case/1')
    await user.click(screen.getByRole('button', { name: 'To decide' }))
    expect(await screen.findByRole('table', { name: 'To decide' })).toBeTruthy()
    expect(window.location.pathname).toBe('/queue')
  })
})

describe('Case view: score and reasons', () => {
  it('shows the numbers, the known status and the reasons, with evidence one click away', async () => {
    await openCase()
    expect(screen.getByText('9 of 27')).toBeTruthy()
    expect(screen.getByText('Previously reported')).toBeTruthy()
    expect(screen.getByText('Under monitoring')).toBeTruthy()
    expect(screen.getByText('Reason for D01')).toBeTruthy()
    expect(screen.queryByText('other.test')).toBeNull()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Evidence for: Rule D01' }))
    expect(screen.getByText('other.test')).toBeTruthy()
  })

  it('keeps "could not check" apart from "not found"', async () => {
    await openCase()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Could not check (1)' }))
    expect(screen.getByText('Reason for P01')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Confirm: Rule P01' })).toBeNull() // Unknown cannot be confirmed
    await user.click(screen.getByRole('button', { name: 'Checked, not found (1)' }))
    expect(screen.getByText('Reason for D02')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Does not apply (1)' })).toBeTruthy()
  })

  it('a person confirms a flag', async () => {
    await openCase({ 'POST /api/v1/flags/501/confirmation': [{ confirmation_id: 1 }, 201] })
    expect(screen.getByText('Not checked by an officer yet')).toBeTruthy()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Confirm: Rule D01' }))
    await waitFor(() => expect(calls('GET', '/api/v1/websites/101/score').length).toBe(2))
    expect(bodyOf('POST', '/api/v1/flags/501/confirmation')).toEqual({ state: 'confirmed' })
  })

  it('no score is never shown as safe', async () => {
    window.history.replaceState(null, '', '/case/1')
    open({ ...CASE_ROUTES, 'GET /api/v1/websites/101/score': [{ score: null }, 200] })
    expect(await screen.findByText(/has not been scored yet. That does not mean it is safe/)).toBeTruthy()
  })

  it('a missing case says so', async () => {
    window.history.replaceState(null, '', '/case/77')
    open({})
    expect((await screen.findByRole('alert')).textContent).toBe('There is no such case.')
  })

  it('a failed part is an error, not an empty answer', async () => {
    await openCase({ 'GET /api/v1/domains/101/intel': [{ detail: 'x' }, 500] })
    await userEvent.setup().click(screen.getByRole('button', { name: 'Domain' }))
    const alerts = await screen.findAllByRole('alert') // the lookups and the blacklist check
    expect(alerts.map((x) => x.textContent?.includes('This part could not be loaded.'))).toEqual([true, true])
  })
})

describe('Case view: look-alikes side by side (Stage 5)', () => {
  it('lines up spelling look-alikes letter by letter; a brand lure gets no side by side', async () => {
    await openCase({
      'GET /api/v1/indicators/101/correlation': [{
        status: { primary: 'previously_reported', secondary: [], facts: [] }, reports: { complaints: 2, batches: 2, first: AT, last: AT },
        indicator: { id: 101, type: 'url', value: 'https://quickprofit-trade.test/join' }, domain: { registrable: 'quickprofit-trade.test' },
        lookalikes: [
          { domain: 'quickprofit-trades.test', method: 'edit_distance', score: 0.95, brand: null, direction: 'new' },
          { domain: 'labbank-official.test', method: 'brand_lure', score: 0.39, brand: 'SYNTHETIC LabBank', direction: 'new' },
        ],
      }, 200],
    })
    await userEvent.setup().click(screen.getByRole('button', { name: 'Domain' }))
    const table = await screen.findByRole('table', { name: 'Looks like' })
    const rows = within(table).getAllByRole('row')
    expect(within(rows[1]).getByRole('img').getAttribute('aria-label')).toBe('quickprofit-trade.test compared with quickprofit-trades.test: 1 letter differs')
    expect(within(rows[2]).queryByRole('img')).toBeNull()
  })
})

describe('Case view: the decision', () => {
  it('without an AI proposal only the actions a person can take are offered', async () => {
    await openCase()
    expect(screen.getByText(/There is no AI classification/)).toBeTruthy()
    expect(screen.queryByRole('radio', { name: 'Accept the AI classification' })).toBeNull()
    expect(screen.getAllByRole('radio').length).toBe(4)
  })

  it('a decision needs its website type, then is sent and the case is read again', async () => {
    let decidedNow = false
    await openCase({
      'GET /api/v1/records/1': () => jsonResponse({ record: decidedNow ? decided() : record() }),
      'POST /api/v1/records/1/decisions': () => { decidedNow = true; return jsonResponse({ decision_id: 1, state: 'modified' }, 201) },
    })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Save decision' }))
    expect(screen.getByRole('alert').textContent).toBe('Choose one action first.')
    await user.click(screen.getByRole('radio', { name: 'Select another category' }))
    await user.click(screen.getByRole('button', { name: 'Save decision' }))
    expect(screen.getByRole('alert').textContent).toBe('Choose the website type.')
    expect(calls('POST', '/api/v1/records/1/decisions')).toEqual([])
    await user.selectOptions(screen.getByLabelText('Website type'), TYPE.code)
    await user.type(screen.getByLabelText('Remarks'), 'SYNTHETIC remark')
    await user.click(screen.getByRole('button', { name: 'Save decision' }))
    expect(await screen.findByText('Category set by an officer')).toBeTruthy()
    expect(bodyOf('POST', '/api/v1/records/1/decisions')).toEqual(
      { action: 'select_other_category', website_type: TYPE.code, remarks: 'SYNTHETIC remark' })
    expect(screen.getByText('A Reviewer who has not decided here must approve this.')).toBeTruthy()
  })

  it('shows a refusal in plain words and does not pretend it was saved', async () => {
    await openCase({ 'POST /api/v1/records/1/decisions': [{ detail: 'remarks_required' }, 422] })
    const user = userEvent.setup()
    await user.click(screen.getByRole('radio', { name: 'Requires further examination' }))
    await user.click(screen.getByRole('button', { name: 'Save decision' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Write the remark first.')
    expect(screen.getByText('No decision yet')).toBeTruthy()
  })

  it('a different Reviewer may approve; one who decided here is told why not', async () => {
    await openCase({ 'GET /api/v1/records/1': [{ record: decided() }, 200],
      'POST /api/v1/records/1/approval': [{ approval_id: 1 }, 201] }, ME_REVIEWER)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Return' }))
    expect(screen.getByRole('alert').textContent).toBe('Write why you return it.')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(bodyOf('POST', '/api/v1/records/1/approval')).toEqual({ decision: 'approved' }))
    cleanup()
    await openCase({ 'GET /api/v1/records/1': [{ record: decided({ decisions: [decision(1, { by: 'demo.reviewer1' })] }) }, 200] }, ME_REVIEWER)
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.getByText(/You decided on this case, so a different Reviewer/)).toBeTruthy()
  })

  it('an Auditor reads everything and can change nothing', async () => {
    await openCase({ 'GET /api/v1/records/1': [{ record: decided() }, 200] }, ME_AUDITOR)
    expect(screen.queryByRole('button', { name: 'Save decision' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Confirm: Rule D01' })).toBeNull()
  })
})

describe('Case view: complaint, evidence and notice', () => {
  it('the complaint text is fetched only when asked for', async () => {
    await openCase({
      'GET /api/v1/revisions/7/indicators': [{ extracted: true, indicators: [{ indicator_id: 101, type: 'url', value: SITE,
        source_field: 'narrative', role: 'scam_site', role_source: 'model' }] }, 200],
      'GET /api/v1/revisions/7/narrative': [{ revision_id: 7, text: 'SYNTHETIC complaint text', cleared_at: null }, 200],
    })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Complaint' }))
    expect(await screen.findByText('AI suggestion, not checked')).toBeTruthy()
    expect(calls('GET', '/api/v1/revisions/7/narrative')).toEqual([])
    await user.click(screen.getByRole('button', { name: 'Show the complaint text' }))
    await waitFor(() => expect(calls('GET', '/api/v1/revisions/7/narrative').length).toBe(1))
  })

  const BUNDLE = { id: 3, manifest_sha256: 'b'.repeat(64), created_by: 'demo.analyst1', created_at: AT, has_wacz: true }
  const NOTICES = 'GET /api/v1/notices?record_id=1'
  const EVIDENCE: Record<string, Reply> = {
    'GET /api/v1/records/1/evidence-bundles': [{ bundles: [BUNDLE] }, 200], [NOTICES]: [{ notices: [] }, 200],
  }

  it('a failed seal check names the file', async () => {
    await openCase({ ...EVIDENCE, 'POST /api/v1/evidence-bundles/3/verify': [{ valid: false, files_checked: 4,
      problems: [{ file: 'files/screenshot.png', problem: 'was changed' }] }, 200] })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Evidence and notice' }))
    await user.click(await screen.findByRole('button', { name: 'Check the file' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('FAILED')
    expect(alert.textContent).toContain('files/screenshot.png')
  })

  it('a notice before approval is refused with the reason', async () => {
    await openCase({ ...EVIDENCE, 'GET /api/v1/notices/prepare?record_id=1': [{ detail: 'record_not_approved' }, 409] })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Evidence and notice' }))
    await user.click(await screen.findByRole('button', { name: 'Prepare a draft notice' }))
    expect((await screen.findByRole('alert')).textContent).toContain('a different Reviewer must first approve')
  })

  it('the notice form needs the officer fields and never fills in legal provisions', async () => {
    await openCase({ ...EVIDENCE,
      'GET /api/v1/notices/prepare?record_id=1': [{ template: { code: 'financial', subject_en: 'SYNTHETIC subject', subject_ta: 'x' },
        suggested_addressees: [{ role: 'registrar', name: 'Lab Registrar One', email: 'abuse@lab-registrar-one.test' }],
        configured_provisions: null, label: 'PLACEHOLDER' }, 200],
      'POST /api/v1/notices': [{ id: 4, ref_no: 'THADAM-DRAFT-2026-000004', state: 'preparing' }, 201] })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Evidence and notice' }))
    await user.click(await screen.findByRole('button', { name: 'Prepare a draft notice' }))
    await user.click(await screen.findByRole('button', { name: 'Use this' }))
    expect((screen.getByLabelText('Legal provisions') as HTMLTextAreaElement).value).toBe('')
    await user.type(screen.getByLabelText('Authorised officer'), 'SYNTHETIC Officer')
    await user.click(screen.getByRole('button', { name: 'Next: check what goes in' }))
    expect(screen.getByRole('alert').textContent).toBe("Write the officer's rank.")
    await user.type(screen.getByLabelText('Rank'), 'SYNTHETIC Rank')
    await user.type(screen.getByLabelText('Authorisation order number'), 'SYN/1')
    await user.type(screen.getByLabelText('Authorisation order date'), '2026-12-01')
    await user.click(screen.getByRole('button', { name: 'Next: check what goes in' }))
    expect(screen.getByRole('alert').textContent).toContain('THADAM never guesses them')
    expect(calls('POST', '/api/v1/notices')).toEqual([])
    await user.type(screen.getByLabelText('Legal provisions'), 'SYNTHETIC provision')
    await user.click(screen.getByRole('button', { name: 'Next: check what goes in' }))
    expect(calls('POST', '/api/v1/notices')).toEqual([]) // Stage 6: step 4 shows what goes in before anything is written
    await user.click(screen.getByRole('button', { name: 'Write the draft' }))
    await waitFor(() => expect(bodyOf('POST', '/api/v1/notices')).toEqual({
      record_ids: [1], addressee_name: 'Lab Registrar One', addressee_email: 'abuse@lab-registrar-one.test',
      officer_name: 'SYNTHETIC Officer', officer_rank: 'SYNTHETIC Rank', authorisation_order_no: 'SYN/1',
      authorisation_order_date: '2026-12-01', provisions: 'SYNTHETIC provision' }))
  })
})

describe('Tamil', () => {
  it('the case view has no English labels left in Tamil', async () => {
    await i18n.changeLanguage('ta')
    window.history.replaceState(null, '', '/case/1')
    open(CASE_ROUTES)
    expect(await screen.findByText('விதி D01')).toBeTruthy()
    expect(screen.queryByText('Reasons')).toBeNull()
    expect(screen.queryByText('Save decision')).toBeNull()
  })
})
