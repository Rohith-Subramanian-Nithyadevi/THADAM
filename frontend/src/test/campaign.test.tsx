// F22: the campaign screen. Everything here is SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import CampaignsPage from '../pages/CampaignsPage'
import { serve } from './fixtures'
import type { Me } from '../api'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

const summary = { id: 1, code: 'CMP-2026-0001', status: 'open', websites: 2, complaints: 3, reported_amount: 1500, names: ['a.test', 'b.test'] }
const end = (id: number, name: string) => ({ id, name, member: true, proof: { source: 'complaint', value: 'ring@labupi', revision_id: id } })
const detail = { ...summary, members: [{ id: 1, name: 'a.test' }, { id: 2, name: 'b.test' }], history: [],
  links: [{ a: end(1, 'a.test'), b: end(2, 'b.test'), type: 'payment_id', strength: 'strong', label_en: 'Same payment ID', label_ta: 'x' },
    { a: end(1, 'a.test'), b: end(2, 'b.test'), type: 'same_ip', strength: 'weak', label_en: 'Same server address', label_ta: 'y' }] }
const me = (role: Me['role']): Me => ({ id: 'u', username: 'u', display_name: 'U', role })
const answers = () => serve(fetchMock, { 'GET /api/v1/campaigns': [{ campaigns: [summary] }, 200], 'GET /api/v1/campaigns/1': [detail, 200] })

it('shows why two websites are linked, and asks for a reason before a change', async () => {
  answers()
  render(<CampaignsPage me={me('analyst')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'CMP-2026-0001' }))
  const table = await screen.findByRole('table', { name: 'Why linked' })
  expect(within(table).getByText('Same payment ID')).toBeTruthy()
  expect(within(table).getAllByText(/ring@labupi/)).toHaveLength(2)
  expect(screen.getByText(/not proof/)).toBeTruthy()
  expect(within(table).queryByText('Same server address')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Show 1 weak links' }))
  expect(within(table).getByText('Same server address')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Take a website out'), { target: { value: '2' } })
  fireEvent.click(screen.getByRole('button', { name: 'Take out' }))
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Write a reason first.')
  expect(fetchMock.mock.calls.every(([, init]) => (init?.method ?? 'GET') === 'GET')).toBe(true)
})

it('an auditor reads but has no buttons that change anything', async () => {
  answers()
  render(<CampaignsPage me={me('auditor')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'CMP-2026-0001' }))
  await screen.findByRole('table', { name: 'Why linked' })
  expect(screen.queryByRole('button', { name: 'Take out' })).toBeNull()
})
