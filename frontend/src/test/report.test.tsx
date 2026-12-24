// F30 (DECISIONS C68): the "Generate report" button, its dialog, and the list on the Reports screen. Everything is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import en from '../locales/en.json'
import ta from '../locales/ta.json'
import { GlowButton, type GlowState } from '../ui/GlowButton'
import { HEALTHY, ME_ANALYST, ME_AUDITOR, serve, type Reply } from './fixtures'

// read from disk: vitest gives empty text for an imported stylesheet
const { readFileSync } = await import('node:fs' as string)
const css: string = readFileSync('src/ui/GlowButton.module.css', 'utf8')
const tokens: string = readFileSync('src/styles/tokens.css', 'utf8')

const fetchMock = vi.fn()
const REV = 1002
const ACK = 'SYNTHETIC-2026120100002'
const SHA = 'ab12'.repeat(16)
const DETAILS = {
  revision_id: REV, complaint_id: 502, ack_no: ACK, is_synthetic: true, latest_revision_id: REV, complaint_at: null, incident_at: null,
  category: null, sub_category: null, sub_sub_category: null, state: null, district: null, police_station: null, complainant_mobile_mask: null,
  amount: null, amount_raw: null, lost_money: null, lost_crypto: null, reported_by: null, ncrp_status: null, narrative_lang: 'en',
  has_narrative: true, saved_at: '2026-12-12T05:36:00+00:00', batch_id: 7, file_name: 'SYNTHETIC.csv', row_no: 2, first_seen: null,
  revisions: [{ revision_id: REV, saved_at: '2026-12-12T05:36:00+00:00', batch_id: 7, file_name: 'SYNTHETIC.csv' }], records: [],
}
const rep = (state: string, extra: Record<string, unknown> = {}) => ({
  id: 9, ref_no: 'THADAM-RPT-2026-000009', complaint_id: 502, revision_id: REV, ack_no: ACK, language: 'en', options: {}, officers_only: true,
  state, error: null, warnings: [], data_fingerprint: null, pdf_sha256: state === 'ready' ? SHA : null, pdf_size: state === 'ready' ? 2_034_000 : null,
  pages: state === 'ready' ? 40 : null, created_by: 'demo.analyst2', created_at: '2026-12-24T04:15:00+00:00', finished_at: null, mine: true,
  can_download: state === 'ready', ...extra,
})
const POST = `POST /api/v1/revisions/${REV}/reports`
const LIST = `GET /api/v1/revisions/${REV}/reports`
const JOB = 'GET /api/v1/reports/9'
const json = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status })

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

function open(routes: Record<string, Reply> = {}, me: unknown = ME_ANALYST, path = `/complaints/${REV}`) {
  window.history.replaceState(null, '', path)
  serve(fetchMock, {
    'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200],
    ...Object.fromEntries([REV, 1003].map((r) => [`GET /api/v1/revisions/${r}/details`, [{ ...DETAILS, revision_id: r, latest_revision_id: r }, 200] as Reply])),
    [LIST]: [{ reports: [] }, 200], ...routes,
  })
  render(<App />)
}
// the parts of the page this file does not serve show their own "Try again": only the glowing button opens a dialog
const button = (name = 'Generate report') => waitFor(() =>
  screen.getAllByRole('button', { name }).find((b) => b.getAttribute('aria-haspopup') === 'dialog') ?? Promise.reject(new Error(name)))
const sent = () => fetchMock.mock.calls.filter((c) => c[1]?.method === 'POST' && String(c[0]).endsWith('/reports')).map((c) => JSON.parse(c[1].body))
const noNavigation = () => vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

describe('Generate report: the dialog', () => {
  it('starts with the agreed choices and sends them', async () => {
    open({ [POST]: [rep('queued'), 201], [JOB]: [rep('building'), 200] })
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
    await userEvent.click(await button('அறிக்கை உருவாக்கு'))
    expect((await screen.findByLabelText('தமிழ்') as HTMLInputElement).checked).toBe(true)
  })

  it('an Auditor cannot choose the complaint text, and is told why', async () => {
    open({ [POST]: [rep('queued', { officers_only: false }), 201], [JOB]: [rep('queued'), 200] }, ME_AUDITOR)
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
  it('goes from preparing to ready, also with the dialog closed; Download saves the file', async () => {
    const click = noNavigation()
    let polls = 0
    open({ [POST]: [rep('queued'), 201], [JOB]: () => json(rep((polls += 1) < 2 ? 'rendering' : 'ready', { warnings: polls < 2 ? [] : ['logo_missing'] })) })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    const busy = await button('Preparing report…')
    expect(busy.getAttribute('aria-busy')).toBe('true')
    await userEvent.keyboard('{Escape}')
    const ready = await button('Report ready · Download')
    expect(ready.getAttribute('aria-busy')).toBeNull()
    expect(screen.getByText('The report is ready to download.').getAttribute('aria-live')).toBe('polite')
    await userEvent.click(ready)
    expect(click).toHaveBeenCalledTimes(1)
    expect((click.mock.contexts[0] as HTMLAnchorElement).getAttribute('href')).toBe('/api/v1/reports/9/pdf')
    const d = within(await screen.findByRole('dialog'))
    expect(d.getByText('Report created without the Wing logo (file not found).')).toBeTruthy()
    expect(d.getByRole('link', { name: 'Download PDF' }).getAttribute('href')).toBe('/api/v1/reports/9/pdf')
    expect(d.getByText('1.9 MB · 40 pages')).toBeTruthy()
    expect(d.getByRole('button', { name: 'Open in new tab' })).toBeTruthy()
    await userEvent.click(d.getByRole('button', { name: 'Make another report' }))
    expect(await d.findByRole('button', { name: 'Make the report' })).toBeTruthy()
  })

  it('Open in new tab reads the file and opens it in another tab', async () => {
    const click = noNavigation()
    URL.createObjectURL = vi.fn(() => 'blob:x')
    let fine = true
    open({ [POST]: [rep('ready'), 200], [JOB]: [rep('ready'), 200],
      'GET /api/v1/reports/9/pdf': () => (fine ? new Response('%PDF-', { status: 200 }) : json({ detail: 'stored_report_damaged' }, 500)) })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    const tab = await screen.findByRole('button', { name: 'Open in new tab' })
    await userEvent.click(tab)
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1))
    const a = click.mock.contexts[0] as HTMLAnchorElement
    expect([a.getAttribute('href'), a.target, a.rel]).toEqual(['blob:x', '_blank', 'noopener'])
    fine = false
    await userEvent.click(tab)
    expect(await screen.findByText('The report could not be opened. Download it instead.')).toBeTruthy()
  })

  it('says the reason of a failure in plain words; Try again asks once more', async () => {
    let n = 0
    open({ [POST]: () => json(rep('queued', { id: (n += 1) === 1 ? 9 : 10 }), 201), [JOB]: [rep('failed', { error: 'convert_timeout' }), 200],
      'GET /api/v1/reports/10': [rep('rendering', { id: 10 }), 200] })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    const d = within(await screen.findByRole('dialog'))
    expect(await d.findByText(/took longer than 60 seconds/)).toBeTruthy()
    await userEvent.keyboard('{Escape}')
    await userEvent.click(await button('Try again'))
    expect(await screen.findByText(/took longer than 60 seconds/)).toBeTruthy()
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Making the PDF…')).toBeTruthy()
    expect(sent()).toHaveLength(2)
  })

  it('a refusal is shown in words', async () => {
    open({ [POST]: [{ detail: 'report_running' }, 409] })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    expect(await screen.findByText(/Another report of yours is still being made/)).toBeTruthy()
  })

  it('Cancel stops it and shows the choices again', async () => {
    open({ [POST]: [rep('queued'), 201], [JOB]: [rep('queued'), 200], 'POST /api/v1/reports/9/cancel': [rep('cancelled'), 200] })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(await screen.findByRole('button', { name: 'Make the report' })).toBeTruthy()
    await userEvent.keyboard('{Escape}')
    expect(await button()).toBeTruthy()
  })

  it('picks up a report that was still being made before a reload', async () => {
    open({ [LIST]: [{ reports: [rep('rendering')] }, 200], [JOB]: [rep('rendering'), 200] })
    await userEvent.click(await button())
    expect(await screen.findByText('Making the PDF…')).toBeTruthy()
  })

  it('starts again with Generate report on another complaint', async () => {
    open({ [POST]: [rep('ready'), 200], [JOB]: [rep('ready'), 200] })
    await userEvent.click(await button())
    await userEvent.click(await screen.findByRole('button', { name: 'Make the report' }))
    await userEvent.keyboard('{Escape}')
    await button('Report ready · Download')
    act(() => {
      window.history.pushState(null, '', '/complaints/1003')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
    expect(await button()).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Report ready · Download' })).toBeNull()
  })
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
})

it('every reason and warning the server can send has words in both languages', () => {
  const python = ['convert_timeout', 'convert_failed', 'build_failed', 'stopped', 'data_damaged', 'complaint_not_found']
  for (const x of [en, ta]) {
    expect(Object.keys(x.creport.err).sort()).toEqual([...python].sort())
    expect(Object.keys(x.creport.warn).sort()).toEqual(['integrity_failed', 'logo_missing'])
    for (const code of ['report_running', 'narrative_not_allowed', 'already_finished', 'not_your_report']) expect(x.refused).toHaveProperty(code)
  }
})

it('report times are Indian time, as in the PDF', async () => {
  const { reportTime } = await import('../pages/ReportBox')
  expect(reportTime('2026-12-24T10:51:00+00:00')).toMatch(/24 Dec 2026, 4:21\s?pm/i)
})
