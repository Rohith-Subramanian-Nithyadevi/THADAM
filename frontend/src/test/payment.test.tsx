// F18: the payment risk panel in the case view, PS (h). Everything here is SYNTHETIC.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import i18n from '../i18n'
import en from '../locales/en.json'
import ta from '../locales/ta.json'
import PaymentTab from '../pages/PaymentTab'
import { ME_ANALYST, ME_AUDITOR, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const AT = '2026-12-16T06:00:00+00:00'
const PS_H: [string, string, string][] = [
  ['payment_mode', 'Payment Mode', 'Card / Gateway'], ['payment_gateway', 'Payment Gateway', 'Not Identified'],
  ['gateway_domain', 'Gateway Domain', 'secure.fastpay-lab.test'], ['beneficiary', 'Beneficiary Information', 'Not Visible'],
  ['anonymous', 'Anonymous Payment Indicator', 'No'], ['suspicious', 'Suspicious Payment Indicator', 'Yes'],
  ['illegal_gateway', 'Illegal/Unauthorised Gateway Indicator', 'Requires Verification'],
  ['red_flags', 'Number of Payment Red Flags', '1'], ['risk_pct', 'Payment Risk Percentage', '41.67%'],
  ['explanation', 'AI Explanation', 'P07: not a gateway THADAM knows.'], ['human', 'Human Verification', 'Pending'],
]
const flag = (code: string, result: boolean | null) => ({
  id: 507, rule_code: code, title_en: 'Unidentified gateway', title_ta: 'அறியப்படாத நுழைவாயில்', ps_reference: 'g.7', family: 'payment',
  weight: 6, applicable: true, result, reason_en: `Reason for ${code}`, reason_ta: `காரணம் ${code}`, evidence: [{ mode: 'gateway' }], human: null,
})
const body = (extra: Record<string, unknown> = {}) => ({
  analysed: true, at: AT, problems: null, run_id: 5, capture_id: 3, ocr_ran: true,
  parameters: PS_H.map(([code, name, value]) => ({ code, name, value, detail: code === 'payment_mode' ? ['Debit/Credit Card', 'Payment gateway'] : [] })),
  flags: [flag('P07', true), flag('P08', null)],
  findings: [
    { mode: 'gateway', mode_label: { en: 'Payment gateway', ta: 'கட்டண நுழைவாயில்' }, extractor: 'dom', value: null, beneficiary: null,
      gateway_domain: 'secure.fastpay-lab.test', gateway_name: null, evidence_sha256: 'b'.repeat(64), quote: null, confidence: null, is_picture: false },
    { mode: 'upi', mode_label: { en: 'UPI', ta: 'UPI' }, extractor: 'ocr', value: 'prize.claim@labupi', beneficiary: 'Kumar Selvam (SYNTHETIC)',
      gateway_domain: null, gateway_name: null, evidence_sha256: 'c'.repeat(64), quote: null, confidence: '0.910', is_picture: true },
  ],
  links: [{ url: 'https://go.hoplink-lab.test/p', outcome: 'success', landed_host: 'quick-collect.test', gateway: null, landed_suspicious: [] }],
  ...extra,
})
const changed = vi.fn()
const show = (reply: unknown, me: unknown = ME_ANALYST, more: Record<string, Reply> = {}, status = 200) => {
  serve(fetchMock, { 'GET /api/v1/websites/5/payment': [reply, status], ...more })
  render(<PaymentTab site={5} me={me as never} onChanged={changed} onSessionEnded={() => undefined} />)
}
const cell = (name: string) => within(screen.getByRole('rowheader', { name }).closest('tr') as HTMLElement)

beforeEach(async () => {
  vi.stubGlobal('fetch', fetchMock)
  await i18n.changeLanguage('en')
})
afterEach(() => {
  cleanup()
  fetchMock.mockReset()
  changed.mockReset()
  vi.unstubAllGlobals()
})

describe('Payment risk panel', () => {
  it('shows the 11 PS (h) parameters by name, in order, with the PS words', async () => {
    show(body())
    const table = await screen.findByRole('table', { name: 'Payment risk' })
    expect(within(table).getAllByRole('rowheader').map((h) => h.textContent)).toEqual(PS_H.map((p) => p[1]))
    for (const [code, name, value] of PS_H) if (code !== 'explanation') expect(cell(name).getByText(value)).toBeTruthy()
    expect(cell('Payment Mode').getByText('Debit/Credit Card, Payment gateway')).toBeTruthy()
  })

  it('gives the reason for each red flag and lets a person mark it', async () => {
    show(body(), ME_ANALYST, { 'POST /api/v1/flags/507/confirmation': [{ confirmation_id: 1 }, 201] })
    const table = await screen.findByRole('table', { name: 'Payment red flags' })
    expect(within(table).getByText('Reason for P07')).toBeTruthy()
    expect(within(table).queryByText('Reason for P08')).toBeNull() // an open question is not a red flag
    await userEvent.setup().click(within(table).getByRole('button', { name: /Confirm.*Unidentified gateway/i }))
    await waitFor(() => expect(changed).toHaveBeenCalled())
  })

  it('an Auditor reads but cannot mark', async () => {
    show(body(), ME_AUDITOR)
    const table = await screen.findByRole('table', { name: 'Payment red flags' })
    expect(within(table).queryByRole('button', { name: /Confirm/i })).toBeNull()
  })

  it('shows how each clue was read, the OCR confidence and the saved file, never a link to the website', async () => {
    show(body())
    const table = await screen.findByRole('table', { name: 'What the page shows' })
    expect(within(table).getByText('91% sure')).toBeTruthy()
    expect(within(table).getByText('Receiver: Kumar Selvam (SYNTHETIC)')).toBeTruthy()
    expect(within(table).getByText('not a known gateway')).toBeTruthy()
    expect(screen.getByText(/led to quick-collect.test/)).toBeTruthy()
    for (const a of screen.getAllByRole('link')) expect(a.getAttribute('href')).toMatch(/^\/api\/v1\//)
  })

  it('a website that was not analysed is Unknown, never No', async () => {
    show(body({ analysed: false, at: null, flags: [], findings: [], links: [],
      parameters: PS_H.map(([code, name]) => ({ code, name, value: code === 'human' ? 'Pending' : 'Unknown', detail: [] })) }))
    await screen.findByRole('table', { name: 'Payment risk' })
    expect(cell('Anonymous Payment Indicator').getByText('Unknown')).toBeTruthy()
    expect(screen.queryByText('No')).toBeNull()
    expect(screen.getAllByText(/not analysed for payments yet/).length).toBeGreaterThan(0)
  })

  it('a failed answer is an error, not an empty panel', async () => {
    show({ detail: 'x' }, ME_ANALYST, {}, 500)
    expect((await screen.findByRole('alert')).textContent).toContain('could not be loaded')
  })

  it('has every text in both languages', () => {
    const keys = (o: object, at = ''): string[] => Object.entries(o).flatMap(([k, v]) => typeof v === 'string' ? [at + k] : keys(v as object, `${at}${k}.`))
    expect(keys(ta.payment).sort()).toEqual(keys(en.payment).sort())
  })
})
