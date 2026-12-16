// F19: the 37 PS (i) parameters. Everything here is SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import RiskProfileTable from '../pages/RiskProfileTable'
import { serve } from './fixtures'

const fetchMock = vi.fn()
const p = (name: string, state: string, en: string) => ({ name, name_ta: `${name} (TA)`, state, rules: ['C03'], reasons: [{ rule_code: 'C03', en, ta: `${en} (TA)` }] })
const BODY = {
  scored: true, run_id: 4, computed_at: '2026-12-16T06:00:00+00:00', counts: { found: 1, not_found: 1, unknown: 1, not_applicable: 0 },
  families: [
    { family: 'website_content', name: 'Website Content Red Flags', name_ta: 'உள்ளடக்கம்', found: 1, parameters: [
      p('Unrealistic offers or returns', 'found', 'The page says "guaranteed 30% weekly".'), p('Urgency or pressure tactics', 'unknown', 'The page was not analysed yet.')] },
    { family: 'domain_infrastructure', name: 'Domain & Infrastructure Red Flags', name_ta: 'டொமைன்', found: 0, parameters: [p('Domain recently registered', 'not_found', 'Registered 900 days ago.')] },
  ],
}
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

it('shows every parameter with the PS words, its state in words and the reason', async () => {
  serve(fetchMock, { 'GET /api/v1/websites/5/risk-profile': [BODY, 200] })
  render(<RiskProfileTable site={5} onSessionEnded={() => undefined} />)
  const table = await screen.findByRole('table', { name: 'Website Content Red Flags' })
  const row = (n: RegExp) => within(within(table).getByRole('rowheader', { name: n }).closest('tr') as HTMLElement)
  expect(row(/Unrealistic offers/).getByText('Found')).toBeTruthy()
  expect(row(/Unrealistic offers/).getByText(/guaranteed 30% weekly/)).toBeTruthy()
  expect(row(/Urgency/).getByText('Unknown')).toBeTruthy()
  expect(screen.getByText('Found: 1 · Checked, not found: 1 · Unknown: 1 · Does not apply: 0')).toBeTruthy()
})

it('a failed answer is shown as a failure, not as an empty profile', async () => {
  serve(fetchMock, { 'GET /api/v1/websites/5/risk-profile': [{ detail: 'x' }, 500] })
  render(<RiskProfileTable site={5} onSessionEnded={() => undefined} />)
  expect((await screen.findByRole('alert')).textContent).toContain('could not be loaded')
  expect(screen.queryByRole('table')).toBeNull()
})
