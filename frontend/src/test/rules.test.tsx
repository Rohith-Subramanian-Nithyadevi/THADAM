// F27: Rules screen. Back-test shows rank and level changes; a refused activation shows the reasons. SYNTHETIC answers.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import RulesPage from '../pages/RulesPage'
import { serve } from './fixtures'
import type { Me } from '../api'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

const me = (role: Me['role']): Me => ({ id: 'u', username: 'u', display_name: 'U', role })
const row = (id: number, version: number, state: string) => ({ id, version, state, sha256: 'ab', note: `SYNTHETIC v${version}`, authored_by: id === 1 ? null : 'admin1', activated_by: null, activated_at: null, created_at: '2026-12-17T10:00:00Z' })
const config = { schema: 's', levels: [{ level: 'low', min_pct: 0 }, { level: 'medium', min_pct: 25 }, { level: 'high', min_pct: 50 }, { level: 'critical', min_pct: 75 }], params: {}, hard_rules: [],
  rules: [{ code: 'C03', family: 'content', title_en: 'Misleading claims', title_ta: 'x', weight: 5, detector: 'misleading_claims' }] }
const test_ = { draft: { id: 2, version: 2 }, active: { id: 1, version: 1 }, websites: 2, moved_up: 1, moved_down: 1, level_changed: 1, unreadable: [], unreachable: [], note: 'n',
  sites: [{ website_id: 8, website: 'a.test', now: { rank: 1, pct: '60.00', level: 'high' }, draft: { rank: 2, pct: '60.00', level: 'high' }, rank_change: -1, level_changed: false },
    { website_id: 9, website: 'b.test', now: { rank: 2, pct: '40.00', level: 'medium' }, draft: { rank: 1, pct: '80.00', level: 'critical' }, rank_change: 1, level_changed: true }] }

it('a reviewer sees what a draft changes, and why it cannot be turned on', async () => {
  serve(fetchMock, {
    'GET /api/v1/rule-configs': [{ configs: [row(1, 1, 'active'), row(2, 2, 'draft')] }, 200],
    'GET /api/v1/rule-configs/2': [{ ...row(2, 2, 'draft'), config }, 200],
    'GET /api/v1/rule-configs/2/back-test': [test_, 200],
    'POST /api/v1/rule-configs/2/activate': [{ detail: { code: 'action_unreachable', reasons: ["'Block' could never be recommended: it needs the level high or critical"] } }, 409],
  })
  render(<RulesPage me={me('reviewer')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Open version 2' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Back-test against the active rules' }))
  const table = await screen.findByRole('table', { name: 'Rank and level of each website' })
  expect(within(table).getByText('up 1')).toBeTruthy()
  expect(within(table).getAllByRole('row')[1].textContent).toContain('b.test') // the website whose level changes comes first
  expect(within(table).getByText(/Critical/)).toBeTruthy()
  expect(within(table).getByText(/level changes/)).toBeTruthy()
  expect(screen.getByText('2 websites: 1 move up, 1 move down, 1 change level.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Turn on' }))
  expect((await screen.findByRole('alert')).textContent).toContain("'Block' could never be recommended")
})

it('only an admin can make a draft; an auditor reads', async () => {
  serve(fetchMock, { 'GET /api/v1/rule-configs': [{ configs: [row(1, 1, 'active')] }, 200], 'GET /api/v1/rule-configs/1': [{ ...row(1, 1, 'active'), config }, 200] })
  render(<RulesPage me={me('auditor')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Open version 1' }))
  await screen.findByRole('table', { name: 'Rules' })
  expect(screen.queryByRole('button', { name: 'Make a draft from this' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Turn on' })).toBeNull()
})

it('an admin edits a weight and saves a draft with a reason', async () => {
  let sent: { config: { rules: { weight: number }[] }; note: string } | null = null
  serve(fetchMock, {
    'GET /api/v1/rule-configs': [{ configs: [row(1, 1, 'active')] }, 200],
    'GET /api/v1/rule-configs/1': [{ ...row(1, 1, 'active'), config }, 200],
    'POST /api/v1/rule-configs': (init?: RequestInit) => { sent = JSON.parse(String(init?.body)); return Promise.resolve(new Response('{"id":3,"version":3,"state":"draft"}', { status: 201 })) },
    'GET /api/v1/rule-configs/3': [{ ...row(3, 3, 'draft'), config }, 200],
  })
  render(<RulesPage me={me('admin')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Open version 1' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Make a draft from this' }))
  fireEvent.change(screen.getByLabelText('Weight of C03'), { target: { value: '9' } })
  fireEvent.change(screen.getByLabelText('Why the rules change (required)'), { target: { value: 'SYNTHETIC test' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  await vi.waitFor(() => expect(sent?.config.rules[0].weight).toBe(9))
  expect(sent!.note).toBe('SYNTHETIC test')
  expect((await screen.findByRole('status')).textContent).toBe('Draft version 3 saved. Run the back-test to see what it changes.')
})
