// F20: the AI suggestion box. Everything here is SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import i18n from '../i18n'
import en from '../locales/en.json'
import ta from '../locales/ta.json'
import SuggestionBox from '../pages/SuggestionBox'
import { ME_ANALYST, ME_AUDITOR, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const pick = (code: string, confidence: string, label: string) => ({ code, confidence, label, label_ta: `${label} (TA)` })
const S = {
  id: 1, created_at: '2026-12-16T06:00:00+00:00', confidence: '0.800', abstained: false, why_abstained: null,
  website_types: [pick('fake_investment_trading', '0.80', 'Fake investment/trading website'), pick('crypto_scam', '0.10', 'Crypto scam website')],
  fraud_types: [pick('upi', '0.70', 'UPI Related Frauds')],
  reasons: [{ signal: 'page', source: 'page', words: '<img src=x> Guaranteed 30% weekly' }, { signal: 'domain_age', source: 'fact', words: 'the domain was registered 9 days before this check' }],
  signals: [{ code: 'page', name: 'Website content', state: 'given', why: null, facts: [], used: true },
    { code: 'payment', name: 'Payment mechanisms', state: 'not_available', why: 'the page was not analysed', facts: [], used: false }],
  reasons_dropped: 1, orders_removed: 0, model: 'qwen3.5:4b', prompt_version: 'x', page_read: true,
}
const show = (suggestion: unknown, me: unknown = ME_ANALYST, more: Record<string, Reply> = {}, requested = false) => {
  serve(fetchMock, { 'GET /api/v1/records/3/suggestion': [{ suggestion, requested }, 200], ...more })
  render(<SuggestionBox record={3} me={me as never} onSessionEnded={() => undefined} />)
}
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

it('shows the best type, the others, the reasons as plain text and says it is advice', async () => {
  show(S)
  expect(await screen.findByText('Fake investment/trading website')).toBeTruthy()
  expect(screen.getByText(/80% by its own estimate/)).toBeTruthy()
  expect(screen.getByText(/Also possible: Crypto scam website \(10%\)/)).toBeTruthy()
  expect(screen.getByText('<img src=x> Guaranteed 30% weekly')).toBeTruthy()
  expect(screen.getByText(/a person decides/)).toBeTruthy()
  expect(screen.getByText(/1 reason\(s\) were left out/)).toBeTruthy()
  expect(screen.getByText(/^the page was not analysed$/)).toBeTruthy()
  expect(document.querySelector('img')).toBeNull()
})

it('when it abstained it says why and shows no percent for the undetermined type', async () => {
  show({ ...S, abstained: true, why_abstained: 'low_confidence', orders_removed: 2,
    website_types: [pick('suspicious_undetermined', '0.00', 'Suspicious website – category undetermined'), pick('fake_loan', '0.40', 'Fake loan website')] })
  expect(await screen.findByText('The AI was not sure enough to name a type.')).toBeTruthy()
  expect(screen.getByText(/It leaned towards: Fake loan website \(40%\)/)).toBeTruthy()
  expect(screen.getByText(/2 sentence\(s\) on the page gave orders to an AI/)).toBeTruthy()
  expect(screen.queryByText(/by its own estimate/)).toBeNull()
})

it('no suggestion yet is not shown as harmless; an officer can ask', async () => {
  show(null, ME_ANALYST, { 'POST /api/v1/records/3/suggestion': [{ queued: true }, 202] })
  expect(await screen.findByText('The AI has not looked at this website yet.')).toBeTruthy()
  await userEvent.setup().click(screen.getByRole('button', { name: 'Ask the AI' }))
  expect(fetchMock.mock.calls.some((c) => (c[1] as RequestInit | undefined)?.method === 'POST')).toBe(true)
})

it('an Auditor reads but cannot ask; a waiting question is said', async () => {
  show(S, ME_AUDITOR, {}, true)
  expect(await screen.findByText('Asked. The AI answers one website at a time.')).toBeTruthy()
  expect(screen.queryByRole('button', { name: /Ask the AI/ })).toBeNull()
})

it('every abstention reason and every PS signal has words in both languages', () => {
  const why = ['model_answer_unusable', 'nothing_to_read', 'page_not_read', 'model_undecided', 'no_reason_found_in_the_material', 'benign_refused_red_flags', 'low_confidence', 'two_types_too_close']
  for (const l of [en, ta]) {
    expect(Object.keys(l.ai.why).sort()).toEqual([...why].sort())
    expect(Object.keys(l.ai.signal)).toHaveLength(12)
  }
})

it('one reason covers every kind of material it stopped, instead of being repeated', async () => {
  const none = (code: string, name: string) => ({ code, name, state: 'missing', why: 'the page was not analysed', facts: [], used: false })
  show({ ...S, signals: [S.signals[0], none('forms', 'Forms and input fields'), none('payment', 'Payment mechanisms')] }, ME_ANALYST)
  const line = (await screen.findByText('the page was not analysed')).closest('li')!
  expect(line.textContent).toBe('Forms and input fields, Payment mechanismsthe page was not analysed')
})
