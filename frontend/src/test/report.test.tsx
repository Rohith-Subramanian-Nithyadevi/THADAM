// F30, F30b (DECISIONS C68, C69): the report button on every row of the complaints list, its dialog, all reports of the list as one
// batch, and the lists on the Reports screen. Everything is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import en from '../locales/en.json'
import ta from '../locales/ta.json'
import { GlowButton, type GlowState } from '../ui/GlowButton'
import { BATCHES, HEALTHY, LIMITS, ME_ANALYST, ME_AUDITOR, serve, type Reply } from './fixtures'

// read from disk: vitest gives empty text for an imported stylesheet
const { readFileSync } = await import('node:fs' as string)
const css: string = readFileSync('src/ui/GlowButton.module.css', 'utf8')
const tokens: string = readFileSync('src/styles/tokens.css', 'utf8')

const fetchMock = vi.fn()
const REV = 1002
const ACK = 'SYNTHETIC-2026120100002'
const SHA = 'ab12'.repeat(16)
const COUNTS = { all: 40, to_decide: 40, returned: 0, to_approve: 0, further: 0, done: 0, no_website: 0 }
const row = (i: number, extra: Record<string, unknown> = {}) => ({
  id: 500 + i, revision_id: 1000 + i, latest_revision_id: 1000 + i, has_text: true, latest_report: null, ack_no: `SYNTHETIC-20261201${String(i).padStart(5, '0')}`,
  batch_id: 9, file_name: 'SYNTHETIC.csv', number: i, row_no: i + 1, status: 'to_decide', returned: false, further: false, category: null, sub_category: 'Loan', amount: null,
  complaint_at: null, websites: [], ...extra,
})
/** What the server would answer for the list; a test changes it to let time pass. */
const server: { rows: ReturnType<typeof row>[]; counts: typeof COUNTS; batch: unknown; limit: number } = { rows: [], counts: COUNTS, batch: null, limit: 100 }
const answer = () => json({ counts: server.counts, offset: 0, limit: 25, complaints: server.rows, report_limit: server.limit, report_batch: server.batch })
const latest = (state: string | null, id = 9) => {
  server.rows = server.rows.map((x) => (x.ack_no === ACK ? { ...x, latest_report: state === null ? null : { id, state, created_at: '2026-12-24T04:15:00+00:00' } } : x) as typeof x)
}
const rep = (state: string, extra: Record<string, unknown> = {}) => ({
  id: 9, ref_no: 'THADAM-RPT-2026-000009', complaint_id: 502, revision_id: REV, ack_no: ACK, language: 'en', options: {}, officers_only: true,
  state, error: null, warnings: [], data_fingerprint: null, pdf_sha256: state === 'ready' ? SHA : null, pdf_size: state === 'ready' ? 2_034_000 : null,
  pages: state === 'ready' ? 40 : null, created_by: 'demo.analyst2', created_at: '2026-12-24T04:15:00+00:00', finished_at: null, mine: true,
  can_download: state === 'ready', ...extra,
})
const POST = `POST /api/v1/revisions/${REV}/reports`
const LIST = `GET /api/v1/revisions/${REV}/reports`
const PAGE = 'GET /api/v1/complaints?show=all&offset=0&limit=25'
const JOB = 'GET /api/v1/reports/9'
const json = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status })

beforeEach(async () => {
  localStorage.clear()
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  Object.assign(server, { rows: [row(1), row(2), row(3)], counts: COUNTS, batch: null, limit: 100 })
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function open(routes: Record<string, Reply> = {}, me: unknown = ME_ANALYST, path = '/complaints?file=all') {
  window.history.replaceState(null, '', path)
  serve(fetchMock, {
    'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], 'GET /api/v1/batches': [{ batches: BATCHES, limits: LIMITS }, 200],
    [PAGE]: answer, [LIST]: [{ reports: [] }, 200], ...routes,
  })
  render(<App />)
}
const NAME: Record<string, string> = { idle: `Generate report for ${ACK}`, busy: `Preparing report for ${ACK}`, queued: `Waiting: report for ${ACK}`,
  ready: `Download report for ${ACK}`, error: `Try again: report for ${ACK}` }
const button = (state = 'idle') => screen.findByRole('button', { name: NAME[state] })
const sent = () => fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST' && String(c[0]).endsWith('/reports')).map((c) => JSON.parse(c[1].body))
const noNavigation = () => vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

describe('Generate report: the dialog', () => {
  it('starts with the agreed choices and sends them', async () => {
    open({ [POST]: () => { latest('building'); return json(rep('queued'), 201) }, [JOB]: [rep('building'), 200] })
    await userEvent.click(await button())
    const d = within(await screen.findByRole('dialog', { name: 'Report about this complaint' }))
    expect((d.getByLabelText('English') as HTMLInputElement).checked).toBe(true)
    expect((d.getByLabelText('Include the complaint text') as HTMLInputElement).checked).toBe(true)
    expect(d.getByText(/recorded in the activity log with your name/)).toBeTruthy()
    expect((d.getByLabelText('Include screenshots and QR pictures') as HTMLInputElement).checked).toBe(true)
    expect((d.getByLabelText('Print suspect links in full') as HTMLInputElement).checked).toBe(false)
    await userEvent.click(d.getByLabelText('தமிழ்'))
    await userEvent.click(d.getByRole('button', { name: 'Make the report' }))
    expect(sent()).toEqual([{ language: 'ta', include_narrative: true, include_screenshots: true, full_links: false }])
    expect(await d.findByText('Collecting the data and checking the stored files…')).toBeTruthy()
  })

  it('takes the language of the screen', async () => {
    await i18n.changeLanguage('ta')
    open()
    await userEvent.click(await screen.findByRole('button', { name: `${ACK}: அறிக்கை உருவாக்கு` }))
    expect((await screen.findByLabelText('தமிழ்') as HTMLInputElement).checked).toBe(true)
  })

  it('an Auditor cannot choose the complaint text, and is told why', async () => {
    open({ [POST]: () => { latest('queued'); return json(rep('queued', { officers_only: false }), 201) }, [JOB]: [rep('queued'), 200] }, ME_AUDITOR)
    await userEvent.click(await button())
    const box = await screen.findByLabelText('Include the complaint text') as HTMLInputElement
    expect(box.disabled).toBe(true)
    expect(box.checked).toBe(false)
    expect(screen.getByText(/Your role may not open the complaint text/)).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Make the report' }))
    expect(sent()[0].include_narrative).toBe(false)
  })

  it('works with the keyboard alone, keeps the focus inside, and Escape gives it back to the button', async () => {
    open({ [LIST]: [{ reports: [rep('ready')] }, 200] })
    const b = await button()
    b.focus()
    await userEvent.keyboard('{Enter}')
    const dialog = await screen.findByRole('dialog')
    await screen.findByRole('link', { name: 'Download PDF: THADAM-RPT-2026-000009' })
    const seen = new Set<string>()
    for (let i = 0; i < 12; i++) {
      await userEvent.tab()
      expect(dialog.contains(document.activeElement)).toBe(true)
      seen.add(document.activeElement!.outerHTML)
    }
    expect(seen.size).toBe(7) // close, language, three choices, make, one download
    for (let i = 0; i < 9; i++) {
      await userEvent.tab({ shift: true })
      expect(dialog.contains(document.activeElement)).toBe(true)
    }
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(b)
    await userEvent.keyboard(' ')
    expect(await screen.findByRole('dialog')).toBeTruthy()
  })

  it('lists earlier reports with date, who, language and hash; an Auditor sees an officer report but no download', async () => {
    open({ [LIST]: [{ reports: [rep('ready', { can_download: false }), rep('ready', { id: 8, ref_no: 'THADAM-RPT-2026-000008', language: 'ta' }),
      rep('failed', { id: 7 })] }, 200] }, ME_AUDITOR)
    await userEvent.click(await button())
    const items = within(await screen.findByRole('region', { name: 'Earlier reports' }))
    const rows = await items.findAllByRole('listitem')
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toMatch(/24 Dec 2026.*demo\.analyst2 · English/)
    expect(rows[0].textContent).toContain('ab12ab12ab12…ab12')
    expect(within(rows[0]).queryByRole('link')).toBeNull()
    expect(rows[0].textContent).toContain('Only for analysts and reviewers')
    expect(within(rows[1]).getByRole('link').getAttribute('href')).toBe('/api/v1/reports/8/pdf')
  })
})

describe('Generate report: every state', () => {
  it('goes from waiting to ready, also with the dialog closed; Download saves the file', async () => {
    const click = noNavigation()
    let state = 'queued'
    open({ [POST]: () => { latest(state); return json(rep('queued'), 201) }, [JOB]: () => json(rep(state, { warnings: state === 'ready' ? ['logo_missing'] : [] })) })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    expect(await screen.findByText('Waiting for its turn…')).toBeTruthy()
    const busy = await button('queued')
    expect(busy.hasAttribute('data-waiting')).toBe(true) // 25 waiting rows must not all spin
    expect(busy.getAttribute('aria-busy')).toBe('true')
    await userEvent.keyboard('{Escape}')
    latest(state = 'rendering')
    const making = await button('busy')
    expect(making.textContent).toContain('Preparing…')
    expect(making.hasAttribute('data-waiting')).toBe(false)
    latest(state = 'ready')
    const ready = await button('ready')
    expect(ready.textContent).toContain('Download')
    expect(ready.getAttribute('aria-busy')).toBeNull()
    expect(screen.getByText('The report is ready to download.').getAttribute('aria-live')).toBe('polite')
    await userEvent.click(ready)
    expect(click).toHaveBeenCalledTimes(1)
    expect((click.mock.contexts[0] as HTMLAnchorElement).getAttribute('href')).toBe('/api/v1/reports/9/pdf')
    const d = within(await screen.findByRole('dialog'))
    expect(await d.findByText('Report created without the Wing logo (file not found).')).toBeTruthy()
    expect(d.getByRole('link', { name: 'Download PDF' }).getAttribute('href')).toBe('/api/v1/reports/9/pdf')
    expect(d.getByText('1.9 MB · 40 pages')).toBeTruthy()
    await userEvent.click(d.getByRole('button', { name: 'Make another report' }))
    expect(await d.findByRole('button', { name: 'Make the report' })).toBeTruthy()
  }, 15000)

  it('never says the PDF failed while the answer about the finished report is on its way', async () => {
    let state = 'rendering'
    let deliver = () => {}
    const slow = new Promise<void>((done) => { deliver = done })
    latest('rendering')
    open({ [JOB]: async () => { if (state === 'ready') await slow; return json(rep(state)) } })
    await userEvent.click(await button('busy'))
    const d = within(await screen.findByRole('dialog'))
    expect(await d.findByText('Making the PDF…')).toBeTruthy()
    latest(state = 'ready')
    await waitFor(() => expect(d.queryByText('Making the PDF…')).toBeNull(), { timeout: 8000 })
    expect(d.queryByText('The PDF could not be made. Try again.')).toBeNull()
    expect(d.queryByRole('button', { name: 'Try again' })).toBeNull()
    deliver()
    expect(await d.findByText('Report THADAM-RPT-2026-000009 is ready.')).toBeTruthy()
  }, 15000)

  it('a finished report is still offered after a reload, and only on its own row', async () => {
    latest('ready')
    open({ [JOB]: [rep('ready'), 200] })
    expect(await button('ready')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: /^Generate report for / })).toHaveLength(2)
    expect(screen.queryByText('The report is ready to download.')).toBeNull() // nobody asked in this visit: nothing is read out
  })

  it('Open in new tab reads the file and opens it in another tab', async () => {
    const click = noNavigation()
    URL.createObjectURL = vi.fn(() => 'blob:x')
    let fine = true
    latest('ready')
    open({ [JOB]: [rep('ready'), 200],
      'GET /api/v1/reports/9/pdf': () => (fine ? new Response('%PDF-', { status: 200 }) : json({ detail: 'stored_report_damaged' }, 500)) })
    await userEvent.click(await button('ready'))
    click.mockClear()
    const tab = await screen.findByRole('button', { name: 'Open in new tab' })
    await userEvent.click(tab)
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1))
    const a = click.mock.contexts[0] as HTMLAnchorElement
    expect([a.getAttribute('href'), a.target, a.rel]).toEqual(['blob:x', '_blank', 'noopener'])
    fine = false
    await userEvent.click(tab)
    expect(await screen.findByText('The report could not be opened. Download it instead.')).toBeTruthy()
  })

  it('says the reason of a failure in plain words; Try again asks for the same once more', async () => {
    latest('failed')
    const options = { include_narrative: false, include_screenshots: false, full_links: true }
    open({ [JOB]: [rep('failed', { error: 'convert_timeout', language: 'ta', options }), 200],
      [POST]: () => { latest('rendering', 10); return json(rep('queued', { id: 10 }), 201) }, 'GET /api/v1/reports/10': [rep('rendering', { id: 10 }), 200] })
    await userEvent.click(await button('error'))
    expect(await screen.findByText(/took longer than 60 seconds/)).toBeTruthy()
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Making the PDF…')).toBeTruthy()
    expect(sent()).toEqual([{ language: 'ta', ...options }])
  })

  it('a refusal is shown in words', async () => {
    open({ [POST]: [{ detail: 'report_running' }, 409] })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    expect(await screen.findByText(/Another report about this complaint is still being made/)).toBeTruthy()
  })

  it('Cancel stops it and shows the choices again', async () => {
    latest('queued')
    open({ [JOB]: [rep('queued'), 200], 'POST /api/v1/reports/9/cancel': () => { latest(null); return json(rep('cancelled')) } })
    await userEvent.click(await button('queued'))
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(await screen.findByRole('button', { name: 'Make the report' })).toBeTruthy()
    await userEvent.keyboard('{Escape}')
    expect(await button()).toBeTruthy()
  })
})

describe('the rows of the complaints list', () => {
  it('every row has a quiet button with a name of its own, and pressing one asks for that complaint without leaving the page', async () => {
    server.rows = Array.from({ length: 25 }, (_, i) => row(i + 1))
    open({ [POST]: () => { latest('queued'); return json(rep('queued'), 201) }, [JOB]: [rep('queued'), 200] })
    await button()
    const all = screen.getAllByRole('button', { name: /^Generate report for / })
    expect(new Set(all.map((b) => b.getAttribute('aria-label'))).size).toBe(25)
    expect(all.every((b) => b.dataset.variant === 'quiet' && b.dataset.size === 'compact')).toBe(true)
    const glowing = [...document.querySelectorAll('button[data-variant="glow"]')]
    expect(glowing.map((b) => b.textContent)).toEqual(['Generate all reports (40)'])
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST').map((c) => c[0])).toEqual([`/api/v1/revisions/${REV}/reports`])
    expect(window.location.pathname).toBe('/complaints')
  })

  it('uses the latest version, also when the row shows an older one', async () => {
    server.rows = [row(2, { revision_id: 900 })]
    open({ [POST]: () => { latest('queued'); return json(rep('queued'), 201) }, [JOB]: [rep('queued'), 200] })
    expect((await screen.findByRole('link', { name: ACK })).getAttribute('href')).toBe('/complaints/900')
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST').map((c) => c[0])).toEqual([`/api/v1/revisions/${REV}/reports`])
  })

  it('Tab goes from the complaint to its button', async () => {
    open({ [`${PAGE}&batch_id=9`]: answer }, ME_ANALYST, '/complaints?file=9')
    const b = await button()
    screen.getByRole('link', { name: ACK }).focus()
    await userEvent.tab()
    expect(document.activeElement).toBe(b)
  })

  it('asks one question every two seconds for the whole page, and stops when nothing is being made', async () => {
    const lists = () => fetchMock.mock.calls.filter((c) => String(c[0]).startsWith('/api/v1/complaints?')).length
    server.rows = [1, 2, 3].map((i) => row(i, { latest_report: { id: i, state: 'queued', created_at: '2026-12-24T04:15:00+00:00' } }))
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      open()
      await screen.findByRole('link', { name: ACK })
      const before = lists()
      await act(() => vi.advanceTimersByTimeAsync(6100))
      expect(lists() - before).toBeGreaterThanOrEqual(2)
      expect(lists() - before).toBeLessThanOrEqual(3)
      expect(fetchMock.mock.calls.some((c) => /\/reports\/\d/.test(String(c[0])))).toBe(false)
      server.rows = [row(1), row(2), row(3)]
      await act(() => vi.advanceTimersByTimeAsync(2100))
      const after = lists()
      await act(() => vi.advanceTimersByTimeAsync(8000))
      expect(lists()).toBe(after)
    } finally {
      vi.useRealTimers()
    }
  })

  it('the complaint page has no report button any more', async () => {
    open({ [`GET /api/v1/revisions/${REV}/details`]: [{
      revision_id: REV, complaint_id: 502, ack_no: ACK, is_synthetic: true, latest_revision_id: REV, complaint_at: null, incident_at: null, category: null,
      sub_category: null, sub_sub_category: null, state: null, district: null, police_station: null, complainant_mobile_mask: null, amount: null,
      amount_raw: null, lost_money: null, lost_crypto: null, reported_by: null, ncrp_status: null, narrative_lang: 'en', has_narrative: true,
      saved_at: '2026-12-12T05:36:00+00:00', batch_id: 7, file_name: 'SYNTHETIC.csv', row_no: 2, first_seen: null,
      revisions: [{ revision_id: REV, saved_at: '2026-12-12T05:36:00+00:00', batch_id: 7, file_name: 'SYNTHETIC.csv' }], records: [] }, 200] }, ME_ANALYST, `/complaints/${REV}`)
    expect(await screen.findByRole('heading', { level: 1, name: ACK })).toBeTruthy()
    expect(document.querySelector('button[data-variant]')).toBeNull()
    expect(screen.queryByRole('button', { name: /report/i })).toBeNull()
  })
})

// ---------------------------------------------------------------- Generate all reports

const all = (state: string, extra: Record<string, unknown> = {}) => ({
  id: 4, ref_no: 'THADAM-RPB-2026-000004', state, total: 40, options: { language: 'en', include_narrative: false, include_screenshots: true, full_links: false },
  officers_only: true, is_synthetic: true, created_at: '2026-12-24T04:15:00+00:00', finished_at: state === 'running' ? null : '2026-12-24T04:17:00+00:00',
  created_by: 'demo.analyst2', mine: true, ready: 0, failed: 0, cancelled: 0, failures: [], can_download: state !== 'running', ...extra,
})
const ASK_ALL = 'POST /api/v1/report-batches'
const MINE = 'GET /api/v1/report-batches?mine=true&limit=4'
const sentAll = () => fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST' && c[0] === '/api/v1/report-batches').map((c) => JSON.parse(c[1].body))
const allButton = (name: string | RegExp = 'Generate all reports (40)') => screen.findByRole('button', { name })

describe('Generate all reports', () => {
  it('says how many, leaves the complaint text out, warns when it is ticked, and sends the filters of the list', async () => {
    open({ [ASK_ALL]: () => { server.batch = all('running'); return json(server.batch, 201) }, [MINE]: [{ batches: [] }, 200],
      'GET /api/v1/complaints?show=to_decide&offset=0&limit=25&batch_id=3&find=loan&high=true&money=to_1l&sort=risk': answer }, ME_ANALYST,
    '/complaints?show=to_decide&file=3&find=loan&high=1&money=to_1l&sort=risk')
    await userEvent.click(await allButton())
    const d = within(await screen.findByRole('dialog', { name: 'Reports for the whole list' }))
    expect(d.getByText(/This creates 40 separate reports/)).toBeTruthy()
    const text = d.getByLabelText('Include the complaint text') as HTMLInputElement
    expect(text.checked).toBe(false)
    expect(d.getByText('The text of 40 complaints will be opened. Each one is recorded in the activity log.')).toBeTruthy()
    await userEvent.click(d.getByRole('button', { name: 'Make 40 reports' }))
    expect(sentAll()).toEqual([{ show: 'to_decide', batch_id: 3, find: 'loan', high: true, money: 'to_1l', sort: 'risk', expected: 40, language: 'en',
      include_narrative: false, include_screenshots: true, full_links: false }])
  })

  it('shows how far it is, can be cancelled, and keeps the finished ones', async () => {
    server.batch = all('running', { ready: 7 })
    open({ [MINE]: [{ batches: [] }, 200], 'POST /api/v1/report-batches/4/cancel': () => {
      server.batch = all('cancelled', { ready: 7, cancelled: 33 }); return json(server.batch) } })
    const b = await allButton('Preparing reports: 7 of 40')
    expect(b.getAttribute('aria-busy')).toBe('true')
    await userEvent.click(b)
    const d = within(await screen.findByRole('dialog'))
    expect(d.getByText('7 of 40')).toBeTruthy()
    expect(d.getByRole('progressbar').getAttribute('value')).toBe('7')
    server.batch = all('running', { ready: 8 })
    expect(await d.findByText('8 of 40')).toBeTruthy()
    await userEvent.click(d.getByRole('button', { name: 'Cancel' }))
    expect(await d.findByText(/Cancelled\. 7 finished reports are kept, 33 were not made\./)).toBeTruthy()
    expect(d.getByRole('link', { name: 'Download all (ZIP)' }).getAttribute('href')).toBe('/api/v1/report-batches/4/zip')
  }, 15000)

  it('when finished it offers the ZIP and says plainly what failed', async () => {
    const click = noNavigation()
    server.batch = all('running', { ready: 39 })
    open({ [MINE]: [{ batches: [all('done', { ready: 39 }), all('done', { id: 2, ref_no: 'THADAM-RPB-2026-000002', ready: 40 })] }, 200] })
    await allButton('Preparing reports: 39 of 40')
    server.batch = all('done', { ready: 39, failed: 1, failures: [{ ack_no: ACK, error: 'convert_timeout' }] })
    const b = await allButton('Download all (ZIP)')
    await userEvent.click(b)
    expect((click.mock.contexts[0] as HTMLAnchorElement).getAttribute('href')).toBe('/api/v1/report-batches/4/zip')
    const d = within(await screen.findByRole('dialog'))
    expect(d.getByText('39 of 40 reports are ready.')).toBeTruthy()
    expect(await d.findByRole('link', { name: 'Download all (ZIP): THADAM-RPB-2026-000002' })).toBeTruthy()
    expect(d.queryByRole('link', { name: 'Download all (ZIP): THADAM-RPB-2026-000004' })).toBeNull() // not the same one twice
    expect(d.getByText(new RegExp(`${ACK}: Making the PDF took longer than 60 seconds`))).toBeTruthy()
    await userEvent.click(d.getByRole('button', { name: 'Make reports again' }))
    expect(await d.findByRole('button', { name: 'Make 40 reports' })).toBeTruthy()
  }, 15000)

  it('over the limit nothing can be asked for, and it says what to do', async () => {
    server.limit = 30
    open({ [MINE]: [{ batches: [] }, 200] })
    await userEvent.click(await allButton())
    const d = within(await screen.findByRole('dialog'))
    expect(d.getByText(/at most 30 reports at a time.*40 complaints/)).toBeTruthy()
    expect(d.queryByRole('button', { name: /^Make/ })).toBeNull()
  })

  it('a list that changed is said in words and counted again', async () => {
    open({ [MINE]: [{ batches: [] }, 200], [ASK_ALL]: () => { server.counts = { ...COUNTS, all: 41 }; return json({ detail: 'list_changed' }, 409) } })
    await userEvent.click(await allButton())
    await userEvent.click(await screen.findByRole('button', { name: 'Make 40 reports' }))
    expect(await screen.findByText(/The list has changed/)).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Make 41 reports' })).toBeTruthy()
  })

  it('an Auditor may make them, but not with the complaint text', async () => {
    open({ [MINE]: [{ batches: [] }, 200] }, ME_AUDITOR)
    await userEvent.click(await allButton())
    expect((await screen.findByLabelText('Include the complaint text') as HTMLInputElement).disabled).toBe(true)
  })

  it('an empty list has no such button', async () => {
    server.rows = []
    server.counts = { ...COUNTS, all: 0 }
    open()
    expect(await screen.findByText(/No complaints yet/)).toBeTruthy()
    expect(document.querySelector('button[data-variant="glow"]')).toBeNull()
  })

  it('works with the keyboard alone: open, choose, make, cancel, download', async () => {
    const zip = noNavigation()
    open({ [MINE]: [{ batches: [] }, 200], [ASK_ALL]: () => { server.batch = all('running'); return json(server.batch, 201) },
      'POST /api/v1/report-batches/4/cancel': () => { server.batch = all('cancelled', { ready: 1, cancelled: 39 }); return json(server.batch) } })
    const b = await allButton()
    b.focus()
    await userEvent.keyboard('{Enter}')
    const dialog = await screen.findByRole('dialog')
    const go = async (name: string, role = 'button') => {
      const target = await within(dialog).findByRole(role, { name })
      for (let i = 0; i < 12 && document.activeElement !== target; i++) await userEvent.tab()
      expect(document.activeElement).toBe(target)
      await userEvent.keyboard('{Enter}')
    }
    await go('Make 40 reports')
    await go('Cancel')
    await go('Download all (ZIP)', 'link')
    expect(zip).not.toHaveBeenCalled() // a plain link: the browser saves it
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(b)
  }, 15000)
})

describe('GlowButton', () => {
  const words: [GlowState, string, string][] = [['idle', 'Generate report', ''], ['busy', 'Preparing report…', 'The report is being prepared.'],
    ['ready', 'Report ready · Download', 'The report is ready to download.'], ['error', 'Try again', 'The report could not be made.']]
  it.each(words)('%s: label, busy mark and spoken text', async (state, label, spoken) => {
    const press = vi.fn()
    render(<GlowButton state={state} onClick={press} />)
    const b = screen.getByRole('button', { name: label })
    expect(b.getAttribute('aria-busy')).toBe(state === 'busy' ? 'true' : null)
    expect(b.querySelector('svg')!.getAttribute('aria-hidden')).toBe('true')
    expect(screen.getByRole('status').textContent).toBe(spoken)
    expect(screen.getByRole('status').getAttribute('aria-live')).toBe('polite')
    b.focus()
    await userEvent.keyboard('{Enter}')
    await userEvent.keyboard(' ')
    expect(press).toHaveBeenCalledTimes(2)
  })

  it('quiet and compact: another look, the same states and rules', () => {
    render(<><GlowButton state="busy" variant="quiet" size="compact" label="Waiting…" name="Waiting: report for X" say="" onClick={() => {}} />
      <GlowButton state="idle" onClick={() => {}} /></>)
    const [q, g] = screen.getAllByRole('button')
    expect([q.dataset.variant, q.dataset.size, g.dataset.variant, g.dataset.size]).toEqual(['quiet', 'compact', 'glow', 'default'])
    expect(q.getAttribute('aria-label')).toBe('Waiting: report for X')
    expect(q.textContent).toBe('Waiting…')
    expect(q.getAttribute('aria-busy')).toBe('true')
    expect(screen.getAllByRole('status')[0].textContent).toBe('')
  })

  it('quiet: nothing glows or moves at rest; the soft glow only on hover and focus; the ring also while making and when ready', () => {
    expect(css).toContain('.quiet .halo, .quiet .ring { opacity: 0; animation: none; }')
    expect(css).toContain('.quiet[data-waiting] .halo::before, .quiet[data-waiting] .ring::before, .quiet[data-waiting] .icon { animation: none; }')
    expect(css).toMatch(/\.quiet:hover \.halo, \.quiet:focus-visible \.halo \{ opacity: \.\d+; \}/)
    expect(css).toMatch(/\.quiet:hover \.ring, \.quiet:focus-visible \.ring, \.quiet\[data-state='busy'\] \.ring, \.quiet\[data-state='ready'\] \.ring, \.quiet\[data-state='error'\] \.ring \{ opacity: 1; \}/)
    expect(css).not.toMatch(/\.quiet\[data-state='(busy|ready|error)'\] \.halo \{ opacity: [^0]/)
  })

  it('stops moving while the tab is hidden', () => {
    render(<GlowButton state="idle" onClick={() => {}} />)
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
    fireEvent(document, new Event('visibilitychange'))
    expect(screen.getByRole('button').hasAttribute('data-paused')).toBe(true)
    hidden.mockReturnValue(false)
    fireEvent(document, new Event('visibilitychange'))
    expect(screen.getByRole('button').hasAttribute('data-paused')).toBe(false)
  })

  const part = (query: string) => css.slice(css.indexOf(query)).split('\n}')[0]
  it('only transform and opacity move, and nothing moves when the system asks for less motion or high contrast', () => {
    for (const [, body] of css.matchAll(/@keyframes \w+ \{(.*)\}$/gm)) {
      for (const [, name] of body.matchAll(/([a-z-]+):/g)) expect(['transform', 'opacity']).toContain(name)
    }
    expect([...css.matchAll(/breathe (\d+)s/g)].every((m) => Number(m[1]) >= 4)).toBe(true)
    expect(part('@media (prefers-reduced-motion: reduce)')).toContain('animation: none !important')
    const high = part('@media (forced-colors: active)')
    expect(high).toContain('.halo, .ring { display: none; }')
    expect(high).toContain('border: 2px solid ButtonText')
    expect(high).toContain('animation: none !important')
  })

  it('label 4.5:1 and ring 3:1, from the colours of the app', () => {
    const token = (name: string) => new RegExp(`${name}: (#[0-9a-f]{6})`).exec(tokens)![1]
    const light = (hex: string) => {
      const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    const ratio = (a: string, b: string) => { const [x, y] = [light(token(a)), light(token(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
    expect(ratio('--on-navy', '--navy')).toBeGreaterThan(4.5)
    expect(ratio('--on-gold', '--gold')).toBeGreaterThan(4.5)
    expect(ratio('--gold', '--navy')).toBeGreaterThan(3)
    expect(ratio('--navy', '--page')).toBeGreaterThan(3)
    expect(ratio('--bad-ink', '--page')).toBeGreaterThan(3)
    expect(ratio('--ink', '--surface')).toBeGreaterThan(4.5)            // quiet: label and border on white
    expect(ratio('--line-strong', '--surface')).toBeGreaterThan(3)
    expect(css.match(/#[0-9a-f]{3,8}\b/gi)).toBeNull()
  })
})

describe('Reports screen', () => {
  it('lists the newest complaint reports with a link to the complaint', async () => {
    open({ 'GET /api/v1/reports?limit=20': [{ reports: [rep('ready'), rep('cancelled', { id: 6 })] }, 200] }, ME_ANALYST, '/reports')
    const box = within(await screen.findByRole('region', { name: 'Complaint reports' }))
    expect((await box.findByRole('link', { name: ACK })).getAttribute('href')).toBe(`/complaints/${REV}`)
    expect(box.getAllByRole('listitem')).toHaveLength(1)
  })

  it('lists the finished batches with their ZIP; an Auditor cannot download an officer\'s', async () => {
    const list = { batches: [all('done', { ready: 39, failed: 1 }), all('running', { id: 5 }), all('done', { id: 3, ready: 40, can_download: false })] }
    open({ 'GET /api/v1/reports?limit=20': [{ reports: [] }, 200], 'GET /api/v1/report-batches?limit=10': [list, 200] }, ME_AUDITOR, '/reports')
    const box = within(await screen.findByRole('region', { name: 'Reports for whole lists' }))
    const items = await box.findAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0].textContent).toContain('39 of 40 reports')
    expect(within(items[0]).getByRole('link').getAttribute('href')).toBe('/api/v1/report-batches/4/zip')
    expect(within(items[1]).queryByRole('link')).toBeNull()
  })
})

it('every reason and warning the server can send has words in both languages', () => {
  const python = ['convert_timeout', 'convert_failed', 'build_failed', 'stopped', 'data_damaged', 'complaint_not_found']
  for (const x of [en, ta]) {
    expect(Object.keys(x.creport.err).sort()).toEqual([...python].sort())
    expect(Object.keys(x.creport.warn).sort()).toEqual(['integrity_failed', 'logo_missing'])
    for (const code of ['report_running', 'narrative_not_allowed', 'already_finished', 'not_your_report', 'batch_running', 'list_changed', 'nothing_to_report',
      'too_many_reports', 'no_report_ready']) expect(x.refused).toHaveProperty(code)
  }
})

it('report times are Indian time, as in the PDF', async () => {
  const { reportTime } = await import('../pages/ReportBox')
  expect(reportTime('2026-12-24T10:51:00+00:00')).toMatch(/24 Dec 2026, 4:21\s?pm/i)
})
