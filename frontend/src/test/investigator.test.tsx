// F28: the investigator box shows every step and the notes as advice; only Analyst and Reviewer can ask. SYNTHETIC answers.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import InvestigatorBox from '../pages/InvestigatorBox'
import { serve } from './fixtures'
import type { Me } from '../api'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

const me = (role: Me['role']): Me => ({ id: 'u', username: 'u', display_name: 'U', role })
const done = { id: 3, website: 'quickprofit-trade.test', requested_by: 'analyst1', requested_at: '2026-12-17T10:00:00Z', status: 'done', model: 'thadam-roles',
  prompt_version: 'investigator-2026.12.17a', finished_at: '2026-12-17T10:01:00Z', notes: 'SYNTHETIC: two websites share one UPI ID.', stop_reason: null, max_steps: 12,
  steps: [{ n: 1, kind: 'tool', tool: 'get_linked_websites', argument: 'quickprofit-trade.test', reason: 'look for links', result: { found: true, linked: [{ link: 'payment_id', website: 'bot-check-shop.test' }] }, at: '2026-12-17T10:00:10Z' },
    { n: 2, kind: 'refused', tool: 'delete_record', argument: 'x', reason: 'r', result: { refused: 'not a read-only tool on the list' }, at: '2026-12-17T10:00:20Z' },
    { n: 3, kind: 'finish', tool: null, argument: null, reason: 'enough', result: null, at: '2026-12-17T10:00:30Z' }] }

it('shows the notes as advice and every step, including a refused one', async () => {
  serve(fetchMock, { 'GET /api/v1/websites/9/investigations': [{ investigations: [done] }, 200] })
  render(<InvestigatorBox site={9} me={me('auditor')} onSessionEnded={() => undefined} />)
  expect(await screen.findByText('SYNTHETIC: two websites share one UPI ID.')).toBeTruthy()
  expect(screen.getByText('Notes (advice, not a finding)')).toBeTruthy()
  const table = screen.getByRole('table', { name: 'Steps the investigator took' })
  expect(within(table).getAllByRole('row')).toHaveLength(4)
  expect(within(table).getByText('get_linked_websites(quickprofit-trade.test)')).toBeTruthy()
  expect(within(table).getByText(/refused: not on the read-only list/)).toBeTruthy()
  expect(table.textContent).toContain('linked: (link: payment_id; website: bot-check-shop.test)')
  expect(table.textContent).not.toContain('[object Object]')
  expect(screen.queryByRole('button', { name: 'Ask the investigator' })).toBeNull() // an Auditor reads only
})

it('an analyst asks; while it waits there is no second button', async () => {
  let asked = 0
  serve(fetchMock, {
    'GET /api/v1/websites/9/investigations': () => Promise.resolve(new Response(JSON.stringify({ investigations: asked ? [{ ...done, status: 'queued', notes: null, steps: [] }] : [] }), { status: 200 })),
    'POST /api/v1/websites/9/investigations': () => { asked += 1; return Promise.resolve(new Response('{"id":4,"status":"queued"}', { status: 201 })) },
  })
  render(<InvestigatorBox site={9} me={me('analyst')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Ask the investigator' }))
  expect(await screen.findByText(/Waiting for the local model/)).toBeTruthy()
  expect(asked).toBe(1)
  expect(screen.queryByRole('button', { name: 'Ask the investigator' })).toBeNull()
})
