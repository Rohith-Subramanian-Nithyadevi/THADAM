// F05 Intake screens (wireframe 02, approved 12 Dec). Every file, number and complaint here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, waitFor, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import {
  BATCHES, FIELDS, LIMITS, ME_ADMIN, ME_ANALYST, ME_AUDITOR, ME_REVIEWER, NARRATIVE, ROWS, batch, jsonResponse, serve, HEALTHY,
  type Reply,
} from './fixtures'

const fetchMock = vi.fn()
const LIST = 'GET /api/v1/batches'

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/intake')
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

const csv = (name = 'SYNTHETIC_new.csv', size = 10) => new File(['x'.repeat(size)], name, { type: 'text/csv' })

async function openIntake(extra: Record<string, Reply> = {}, me: unknown = ME_ANALYST) {
  serve(fetchMock, {
    'GET /api/v1/auth/me': [me, 200],
    [LIST]: [{ batches: BATCHES, limits: LIMITS }, 200],
    'GET /api/v1/health': [HEALTHY, 200],
    ...extra,
  })
  render(<App />)
  await screen.findByText(/SYNTHETIC test files only/)
}

async function openAt(path: string, routes: Record<string, Reply>) {
  window.history.replaceState(null, '', path)
  serve(fetchMock, { 'GET /api/v1/auth/me': [ME_ANALYST, 200], 'GET /api/v1/health': [HEALTHY, 200], ...routes })
  render(<App />)
}

async function openEmpty(limits = LIMITS) {
  serve(fetchMock, { 'GET /api/v1/auth/me': [ME_ANALYST, 200], [LIST]: [{ batches: [], limits }, 200] })
  render(<App />)
  await screen.findByText(/Up to \d+ MB/)
  await waitFor(() => expect(calls('GET', '/api/v1/batches')).toHaveLength(1))
}

const rowOf = (table: HTMLElement, text: string) => within(table).getByText(text).closest('tr') as HTMLElement

describe('Intake: who sees it', () => {
  it('Analyst and Reviewer have Intake in the menu', async () => {
    await openIntake()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Complaints' }).getAttribute('aria-current')).toBe('page')
    cleanup()
    await openIntake({}, ME_REVIEWER)
    expect(screen.getByRole('heading', { level: 1, name: 'Upload a file' })).toBeTruthy()
  })

  it.each([['Admin', ME_ADMIN], ['Auditor', ME_AUDITOR]])('%s cannot upload: /intake shows the Dashboard', async (_, me) => {
    serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200] })
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(!!within(nav).queryByRole('link', { name: 'Complaints' })).toBe(me === ME_AUDITOR)   // the Auditor reads the list
    expect(calls('GET', '/api/v1/batches')).toEqual([])
  })
})

describe('Intake: upload', () => {
  it('shows the limits from the server; the SYNTHETIC-only sentence only while the real-data gate is on', async () => {
    await openIntake()
    expect(screen.getByText(/Up to 50 MB, 200,000 rows/)).toBeTruthy()
    cleanup()
    fetchMock.mockClear()
    await openEmpty({ ...LIMITS, real_data_allowed: true })
    await waitFor(() => expect(screen.queryByText(/SYNTHETIC test files only/)).toBeNull())
  })

  it('sends the file as it is, with its name encoded, then shows it among the files', async () => {
    const created = batch(20, { file_name: 'SYNTHETIC புகார்.csv', state: 'queued', row_count: 120, ok_count: 0 })
    await openIntake({ 'POST /api/v1/batches': [{ batch: created, duplicate: false }, 201] })
    const file = csv('SYNTHETIC புகார்.csv')
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), file)
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    const [, init] = calls('POST', '/api/v1/batches')[0]
    expect(init.body).toBe(file)
    expect(init.headers['Content-Type']).toBe('application/octet-stream')
    expect(init.headers['X-Requested-With']).toBe('thadam')
    expect(init.headers['X-File-Name']).toBe(encodeURIComponent('SYNTHETIC புகார்.csv'))
    await waitFor(() => expect(window.location.pathname + window.location.search).toBe('/complaints?new=20'))
  })

  it('the same file again: says so and points at the earlier entry', async () => {
    await openIntake({ 'POST /api/v1/batches': [{ batch: BATCHES[3], duplicate: true }, 200] })
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), csv())
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    await waitFor(() => expect(window.location.pathname + window.location.search).toBe(`/complaints?same=${BATCHES[3].id}`))
    expect(await screen.findByText(/This file was uploaded before/)).toBeTruthy()
  })

  it.each([
    ['not_synthetic', 422, 'Real complaint data is not accepted yet. Only SYNTHETIC test files can be used until the real-data checks are done.'],
    ['file_type', 422, 'This is not a CSV or .xlsx file. Old .xls files are not accepted: save the file as .xlsx.'],
    ['encoding', 422, 'This CSV is not in UTF-8. Open it and save it again as "CSV UTF-8".'],
    ['file_too_large', 413, 'The file is larger than 50 MB.'],
    ['something_new', 422, 'The file was not accepted. Tell your system administrator (reason: something_new).'],
  ])('a refused file (%s) gets one plain sentence', async (code, status, text) => {
    await openIntake({ 'POST /api/v1/batches': [{ detail: code }, status] })
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), csv())
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect((await screen.findByRole('alert')).textContent).toBe(text)
  })

  it('a file over the limit is refused before sending', async () => {
    await openEmpty({ ...LIMITS, max_bytes: 5 })
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), csv('big.csv', 6))
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect(calls('POST', '/api/v1/batches')).toEqual([])
    expect((await screen.findByRole('alert')).textContent).toBe('The file is larger than 0 MB.')
  })

  it('Upload without a file asks for one', async () => {
    await openIntake()
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Choose a file first.')
    expect(calls('POST', '/api/v1/batches')).toEqual([])
  })
})

describe('Intake: column matching', () => {
  const waiting = BATCHES[1]
  const routes = (extra: Record<string, Reply> = {}): Record<string, Reply> => ({
    'POST /api/v1/batches': [{ batch: waiting, duplicate: false }, 202],
    [`GET /api/v1/batches/${waiting.id}`]: [waiting, 200],
    'GET /api/v1/ncrp-fields': [FIELDS, 200],
    ...extra,
  })

  async function startMatching(extra: Record<string, Reply> = {}) {
    await openIntake(routes(extra))
    const file = csv('SYNTHETIC_district_layout_A.csv')
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), file)
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    await screen.findByRole('heading', { level: 1, name: 'Match the columns' })
    return file
  }

  it('a new layout opens matching; saving sends the same file again', async () => {
    let posts = 0
    const file = await startMatching({
      [`POST /api/v1/batches/${waiting.id}/mapping`]: [{ profile: { id: 9, name: 'District layout A' }, next: 'send_file_again' }, 200],
      'POST /api/v1/batches': () => {
        posts += 1
        const body = posts === 1 ? { batch: waiting, duplicate: false } : { batch: { ...waiting, state: 'queued', row_count: 40 }, duplicate: false }
        return new Response(JSON.stringify(body), { status: posts === 1 ? 202 : 201 })
      },
    })
    expect(screen.getByText(/PLACEHOLDER - NOT THE OFFICIAL SCHEMA/)).toBeTruthy()
    // One list per column in the file; a column whose name matches a field is chosen already.
    expect((screen.getByLabelText('Ack Number') as HTMLSelectElement).value).toBe('')
    await userEvent.selectOptions(screen.getByLabelText('Ack Number'), 'Acknowledgement_No')
    await userEvent.selectOptions(screen.getByLabelText('Victim Phone'), 'Complainant_Mobile')
    expect(screen.getByText('Personal: kept only as a fingerprint')).toBeTruthy()
    await userEvent.selectOptions(screen.getByLabelText('Details'), 'Crime_Additional_Information')
    await userEvent.type(screen.getByLabelText('Name for this column layout'), 'District layout A')
    await userEvent.click(screen.getByRole('button', { name: 'Save and process the file' }))
    const [, init] = calls('POST', `/api/v1/batches/${waiting.id}/mapping`)[0]
    expect(JSON.parse(init.body)).toEqual({ name: 'District layout A', columns: {
      'Ack Number': 'Acknowledgement_No', 'Victim Phone': 'Complainant_Mobile', Details: 'Crime_Additional_Information',
      'Extra Column': null } })
    await waitFor(() => expect(window.location.search).toBe(`?new=${waiting.id}`))
    const sent = calls('POST', '/api/v1/batches')
    expect(sent).toHaveLength(2)
    expect(sent[1][1].body).toBe(file)
  })

  it('a column whose name is a field name is chosen already', async () => {
    const same = { ...waiting, header_list: ['acknowledgement_no', 'Notes'] }
    await openIntake(routes({ [`GET /api/v1/batches/${waiting.id}`]: [same, 200] }))
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), csv())
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect(((await screen.findByLabelText('acknowledgement_no')) as HTMLSelectElement).value).toBe('Acknowledgement_No')
    expect((screen.getByLabelText('Notes') as HTMLSelectElement).value).toBe('')
  })

  it('checks the matching before sending it', async () => {
    await startMatching()
    await userEvent.type(screen.getByLabelText('Name for this column layout'), 'X')
    await userEvent.click(screen.getByRole('button', { name: 'Save and process the file' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Choose which column holds Acknowledgement_No.')
    await userEvent.selectOptions(screen.getByLabelText('Ack Number'), 'Acknowledgement_No')
    await userEvent.selectOptions(screen.getByLabelText('Details'), 'Acknowledgement_No')
    await userEvent.click(screen.getByRole('button', { name: 'Save and process the file' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Acknowledgement_No is chosen for more than one column.')
    expect(calls('POST', `/api/v1/batches/${waiting.id}/mapping`)).toEqual([])
    // Changing a choice clears the old message, so it never describes a state that is gone.
    await userEvent.selectOptions(screen.getByLabelText('Details'), '')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('opened from its card (file not in memory): saved, then asks for the file again', async () => {
    window.history.replaceState(null, '', `/intake?match=${waiting.id}`)
    serve(fetchMock, { 'GET /api/v1/auth/me': [ME_ANALYST, 200], [LIST]: [{ batches: BATCHES, limits: LIMITS }, 200], ...routes({
      [`POST /api/v1/batches/${waiting.id}/mapping`]: [{ profile: { id: 9, name: 'L' }, next: 'send_file_again' }, 200],
    }) })
    render(<App />)
    await screen.findByRole('heading', { level: 1, name: 'Match the columns' })
    await userEvent.selectOptions(await screen.findByLabelText('Ack Number'), 'Acknowledgement_No')
    await userEvent.type(screen.getByLabelText('Name for this column layout'), 'L')
    await userEvent.click(screen.getByRole('button', { name: 'Save and process the file' }))
    expect((await screen.findByRole('status')).textContent).toBe(
      'Column layout saved. Choose the same file again and press Upload.')
    expect(window.location.search).toBe('')
    expect(calls('POST', '/api/v1/batches')).toEqual([])
  })
})

describe('Intake: one file', () => {
  const done = BATCHES[2]
  const rowsUrl = (state = '') => `GET /api/v1/batches/${done.id}/rows?${state ? `state=${state}&` : ''}offset=0&limit=100`

  async function openFile(extra: Record<string, Reply> = {}) {
    await openAt(`/intake/${done.id}`, {
      [`GET /api/v1/batches/${done.id}`]: [done, 200],
      [rowsUrl()]: [{ rows: ROWS }, 200],
      [rowsUrl('quarantined')]: [{ rows: ROWS.slice(1) }, 200],
      'GET /api/v1/revisions/1002/narrative': [NARRATIVE, 200],
      ...extra,
    })
    // Stage 4 (C56): a file has its own page; its rows are the third tab.
    await userEvent.click(await screen.findByRole('button', { name: 'Rows and corrections' }))
    return await screen.findByRole('table', { name: 'Rows' })
  }

  it('shows counts, rows and plain reasons that never show the cell', async () => {
    const rows = await openFile()
    expect(screen.getByRole('heading', { level: 1, name: done.file_name })).toBeTruthy()
    expect(within(rowOf(rows, 'SYNTHETIC-2026120100002')).getByText('******0101')).toBeTruthy()
    expect(screen.getByText('Acknowledgement_No is missing')).toBeTruthy()
    expect(screen.getByText('Cell in column Suspect_UPI_ID starts like a spreadsheet formula')).toBeTruthy()
    expect(screen.getByText('Rows set aside are not saved. Correct them in NCRP; they arrive again in a later daily file.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Retry/ })).toBeNull()
  })

  it('the Set aside tab asks the server for those rows only', async () => {
    await openFile()
    await userEvent.click(screen.getByRole('button', { name: 'Set aside (5)' }))
    expect(calls('GET', `/api/v1/batches/${done.id}/rows?state=quarantined&offset=0&limit=100`)).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Set aside (5)' }).getAttribute('aria-pressed')).toBe('true')
  })

  it('complaint text: warning first, tokens marked, never read as HTML, focus moves and comes back', async () => {
    await openFile()
    const link = screen.getByRole('button', { name: 'Show text' })
    await userEvent.click(link)
    const panel = await screen.findByRole('region', { name: 'Complaint text · SYNTHETIC-2026120100002' })
    expect(within(panel).getByText(/may still contain other people's personal data/)).toBeTruthy()
    expect(within(panel).getAllByText('[COMPLAINANT_MOBILE]')[0].className).toBe('tok')
    expect(panel.querySelector('b')).toBeNull() // "<b>" in complaint text stays text
    expect(within(panel).getByText(/<b>bold\?<\/b>/)).toBeTruthy()
    expect(within(panel).getByText('Language: English · replaced: mobile 2, e-mail 1, name 1')).toBeTruthy()
    expect(within(panel).getByText('Opening this text is recorded in the activity log with your name.')).toBeTruthy()
    expect(document.activeElement).toBe(within(panel).getByRole('heading', { level: 2 }))
    await userEvent.click(within(panel).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('region', { name: /Complaint text/ })).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Show text' }))
  })

  it('a stopped file shows the reason the server recorded', async () => {
    const failed = BATCHES[4]
    await openAt(`/intake/${failed.id}`, {
      [`GET /api/v1/batches/${failed.id}`]: [failed, 200],
      [`GET /api/v1/batches/${failed.id}/rows?offset=0&limit=100`]: [{ rows: [] }, 200],
    })
    await userEvent.click(await screen.findByRole('button', { name: 'Rows and corrections' }))
    expect((await screen.findByText(/^This file stopped/)).textContent).toBe(
      'This file stopped: Stopped after 3 attempts: OperationalError: server closed the connection')
    expect(screen.queryByRole('button', { name: /Restart/ })).toBeNull()
  })

  it('the link above the title returns to the complaints of the file', async () => {
    await openFile()
    await userEvent.click(screen.getByRole('link', { name: 'Back to the complaints of this file' }))
    await waitFor(() => expect(window.location.pathname + window.location.search).toBe(`/complaints?file=${done.id}`))
  })
})

describe('Intake in Tamil', () => {
  it('titles and set-aside reasons are in Tamil', async () => {
    await openAt('/intake/7?tab=rows', {
      [`GET /api/v1/batches/7`]: [BATCHES[2], 200],
      ['GET /api/v1/batches/7/rows?offset=0&limit=100']: [{ rows: ROWS }, 200],
    })
    await screen.findByRole('button', { name: 'Rows and corrections' })
    await userEvent.click(screen.getByRole('button', { name: 'தமிழ்' }))
    await userEvent.click(await screen.findByRole('button', { name: 'வரிசைகளும் திருத்தங்களும்' }))
    expect(await screen.findByText('Suspect_UPI_ID நெடுவரிசையில் உள்ள கலம் விரிதாள் சூத்திரம் போலத் தொடங்குகிறது')).toBeTruthy()
    expect(screen.getByText('Acknowledgement_No இல்லை')).toBeTruthy()
  })
})

// 20 Dec: all tabs of one browser share one sign-in. Signing in as another account in a second tab left this tab on
// Intake, and every request then failed with 403 "forbidden" (reason: http_403). The screen now re-checks who is signed in.
describe('Intake: the browser is now signed in as another account', () => {
  // The first answer is the Analyst; every later answer is the account that signed in in another tab.
  function meThen(later: unknown): Reply {
    let n = 0
    return () => jsonResponse(n++ === 0 ? ME_ANALYST : later, 200)
  }

  it('a 403 on the list re-checks who is signed in and moves to that account, with a notice', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': meThen(ME_ADMIN),
      [LIST]: [{ detail: 'forbidden' }, 403],
      'GET /api/v1/health': [HEALTHY, 200],
    })
    render(<App />)
    const notice = await screen.findByText(/^This browser is now signed in as SYNTHETIC Admin \(Admin\)/)
    expect(notice.textContent).toBe('This browser is now signed in as SYNTHETIC Admin (Admin), for example from another tab. '
      + 'The screens of the earlier account were closed. To work as another person, sign out and sign in again.')
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).queryByRole('link', { name: 'Intake' })).toBeNull()
    await waitFor(() => expect(window.location.pathname).toBe('/')) // the address follows just after the screen
  })

  it('a 403 on upload does the same', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': meThen(ME_AUDITOR),
      [LIST]: [{ batches: BATCHES, limits: LIMITS }, 200],
      'POST /api/v1/batches': [{ detail: 'forbidden' }, 403],
      'GET /api/v1/health': [HEALTHY, 200],
    })
    render(<App />)
    await screen.findByText(/SYNTHETIC test files only/)
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), csv())
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect(await screen.findByText(/^This browser is now signed in as SYNTHETIC Auditor \(Auditor\)/)).toBeTruthy()
    expect(within(screen.getByRole('navigation', { name: 'Main menu' })).queryByRole('link', { name: 'Intake' })).toBeNull()
  })

  it('coming back to the tab re-checks, so the stale screen is never used', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': meThen(ME_ADMIN),
      [LIST]: [{ batches: BATCHES, limits: LIMITS }, 200],
      'GET /api/v1/health': [HEALTHY, 200],
    })
    render(<App />)
    await screen.findByText(/SYNTHETIC test files only/)
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText(/^This browser is now signed in as SYNTHETIC Admin \(Admin\)/)).toBeTruthy()
  })

  it('the same account answering again changes nothing', async () => {
    await openIntake()
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await screen.findByText(/SYNTHETIC test files only/)
    expect(calls('GET', '/api/v1/auth/me').length).toBe(2)
    expect(screen.queryByText(/This browser is now signed in as/)).toBeNull()
  })

  it('signed out in another tab: back to sign in, with the session-ended notice', async () => {
    let n = 0
    serve(fetchMock, {
      'GET /api/v1/auth/me': () => (n++ === 0 ? jsonResponse(ME_ANALYST, 200) : jsonResponse({ detail: 'login_required' }, 401)),
      [LIST]: [{ batches: BATCHES, limits: LIMITS }, 200],
      'GET /api/v1/health': [HEALTHY, 200],
    })
    render(<App />)
    await screen.findByText(/SYNTHETIC test files only/)
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText('Your session has ended. Please sign in again.')).toBeTruthy()
  })

  it('a refused request header gets a plain sentence, not a code', async () => {
    await openIntake({ 'POST /api/v1/batches': [{ detail: 'request_not_allowed' }, 403] })
    await userEvent.upload(screen.getByLabelText('Daily NCRP file (CSV or Excel)'), csv())
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect((await screen.findByRole('alert')).textContent).toBe(
      'THADAM did not accept this request from this page. Open THADAM at http://127.0.0.1:8080, sign in and try again.')
  })
})
