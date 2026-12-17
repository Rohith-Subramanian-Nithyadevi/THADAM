// F29: audit log screen (filters, chain check, paging) and the all-notices list. SYNTHETIC answers.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import AuditPage from '../pages/AuditPage'
import NoticesPage from '../pages/NoticesPage'
import { serve } from './fixtures'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

const ev = (seq: number, action = 'auth.login') => ({ seq, occurred_at: '2026-12-17T10:00:00Z', actor: seq % 2 ? 'auditor1' : null, actor_kind: seq % 2 ? 'user' : 'system', action, entity_type: 'user', entity_id: 'u', payload: { ok: true }, event_hash: 'ab' })

it('reads the log newest first, checks the chain and loads older entries', async () => {
  serve(fetchMock, {
    'GET /api/v1/audit/events': [{ events: [ev(5), ev(4)], older: 4, total: 5 }, 200],
    'GET /api/v1/audit/events?before_seq=4': [{ events: [ev(3)], older: null, total: 5 }, 200],
    'GET /api/v1/audit/events?action=notice.': [{ events: [ev(2, 'notice.download')], older: null, total: 5 }, 200],
    'POST /api/v1/audit/verify': [{ valid: false, checked: 5, first_broken_seq: 1, problem: 'event_hash does not match' }, 200],
  })
  render(<AuditPage onSessionEnded={() => undefined} />)
  const table = await screen.findByRole('table', { name: 'Audit entries' })
  expect(within(table).getAllByRole('row')).toHaveLength(3)
  expect(within(table).getByText('THADAM (system)')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Show older entries' }))
  await vi.waitFor(() => expect(within(table).getAllByRole('row')).toHaveLength(4))
  expect(screen.queryByRole('button', { name: 'Show older entries' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Check the chain' }))
  expect((await screen.findByRole('alert')).textContent).toBe('The chain is broken at entry 1: event_hash does not match')
  fireEvent.change(screen.getByLabelText('Action starts with'), { target: { value: 'notice.' } })
  fireEvent.click(screen.getByRole('button', { name: 'Filter' }))
  expect(await screen.findByText('notice.download')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Download CSV' }).getAttribute('href')).toBe('/api/v1/audit/events.csv?action=notice.')
})

it('lists every notice with its state, cases and files', async () => {
  const open = vi.fn()
  serve(fetchMock, { 'GET /api/v1/notices': [{ notices: [
    { id: 2, ref_no: 'THADAM/N/2026/0002', created_at: '2026-12-17T10:00:00Z', created_by: 'analyst1', template: 't', state: 'approved', records: [{ record_id: 7, bundle_id: 1, still_current: false }] },
    { id: 1, ref_no: 'THADAM/N/2026/0001', created_at: '2026-12-16T10:00:00Z', created_by: 'analyst1', template: 't', state: 'preparing', records: [{ record_id: 6, bundle_id: 2, still_current: true }] }] }, 200] })
  render(<NoticesPage onOpenCase={open} onSessionEnded={() => undefined} />)
  const table = await screen.findByRole('table', { name: 'Draft notices' })
  expect(within(table).getByText('Draft approved, not issued')).toBeTruthy()
  expect(within(table).getAllByRole('link', { name: 'DOCX' })).toHaveLength(1) // files only once written
  expect(within(table).getByText(/case changed since/)).toBeTruthy()
  fireEvent.click(within(table).getByRole('button', { name: 'Case 7' }))
  expect(open).toHaveBeenCalledWith(7)
  fireEvent.change(screen.getByLabelText('Show'), { target: { value: 'preparing' } })
  expect(within(screen.getByRole('table', { name: 'Draft notices' })).getAllByRole('row')).toHaveLength(2)
})
