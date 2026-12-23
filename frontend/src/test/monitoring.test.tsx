// F23: the Monitoring screen and the watch box. Everything here is SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import MonitoringPage from '../pages/MonitoringPage'
import WatchBox from '../pages/WatchBox'
import { listChange } from '../monitoring'
import { serve } from './fixtures'
import type { Me } from '../api'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

const me = (role: Me['role']): Me => ({ id: 'u', username: 'u', display_name: 'U', role })
const target = { id: 4, website_id: 9, website: 'festival-deals-shop.test', tier: 'daily', active: true, next_due_at: '2026-12-18T10:00:00Z', last_run_at: null, checking: false, open_alerts: 1 }
const alert = { id: 7, website: 'festival-deals-shop.test', website_id: 9, type: 'payment_identifier_change', name_en: 'Payment identifier change', name_ta: 'x', severity: 'high',
  before: ['upi_vpa:festival.deals1@labupi'], after: ['upi_vpa:festival.deals2@labupi'], detected_at: '2026-12-17T10:00:00Z', state: 'open', acknowledged_by: null, acknowledged_at: null, note: null }

it('shows the change with its level in words, before and after, and the export links', async () => {
  serve(fetchMock, { 'GET /api/v1/monitor/targets': [{ targets: [target] }, 200], 'GET /api/v1/alerts?state=open': [{ alerts: [alert] }, 200] })
  render(<MonitoringPage me={me('analyst')} onSessionEnded={() => undefined} />)
  const table = await screen.findByRole('table', { name: 'Changes' })
  expect(within(table).getByText('Payment identifier change')).toBeTruthy()
  expect(within(table).getByText('High')).toBeTruthy()
  expect(within(table).getByText('festival.deals1@labupi')).toBeTruthy()
  expect(within(table).getByText('festival.deals2@labupi')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Download Excel' }).getAttribute('href')).toBe('/api/v1/alerts.xlsx?state=open')
  // Stage 7 (C59): the website opens its profile in THADAM; the watched sites are on their own tab.
  expect(within(table).getByRole('link', { name: 'festival-deals-shop.test' }).getAttribute('href')).toBe('/websites/9')
  fireEvent.click(screen.getByRole('button', { name: /^Watched websites/ }))
  expect(window.location.search).toBe('?tab=watched')
  expect(await screen.findByRole('button', { name: 'Check festival-deals-shop.test now' })).toBeTruthy()
  window.history.replaceState(null, '', '/')
})

it('an auditor reads but cannot acknowledge or check', async () => {
  serve(fetchMock, { 'GET /api/v1/monitor/targets': [{ targets: [target] }, 200], 'GET /api/v1/alerts?state=open': [{ alerts: [alert] }, 200] })
  render(<MonitoringPage me={me('auditor')} onSessionEnded={() => undefined} />)
  await screen.findByRole('table', { name: 'Changes' })
  expect(screen.queryByRole('button', { name: 'Mark as seen' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: /^Watched websites/ }))
  await screen.findByText('festival-deals-shop.test')
  expect(screen.queryByRole('button', { name: /Check .* now/ })).toBeNull()
  window.history.replaceState(null, '', '/')
})

it('the case view offers to start watching a website that is not watched', async () => {
  let posted: unknown = null
  serve(fetchMock, { 'GET /api/v1/monitor/targets?website_id=9': [{ targets: [] }, 200],
    'POST /api/v1/monitor/targets': (init?: RequestInit) => { posted = JSON.parse(String(init?.body)); return Promise.resolve(new Response('{"id":1}', { status: 201 })) } })
  render(<WatchBox site={9} me={me('reviewer')} onSessionEnded={() => undefined} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Start watching' }))
  await vi.waitFor(() => expect(posted).toEqual({ website_id: 9, tier: 'daily' }))
})

it('a list is read as what went, what came and how many stayed; a page fingerprint is cut short; a note opens when asked', async () => {
  expect(listChange(['a', 'b'], ['b', 'c'])).toEqual({ gone: ['a'], came: ['c'], same: 1 })
  expect(listChange('a', ['a'])).toBeNull()
  let posted: unknown = null
  const page = { ...alert, id: 8, type: 'content_change', name_en: 'Website content change', before: 'a'.repeat(64), after: `b1${'c'.repeat(62)}` }
  serve(fetchMock, { 'GET /api/v1/monitor/targets': [{ targets: [target] }, 200], 'GET /api/v1/alerts?state=open': [{ alerts: [page] }, 200],
    'POST /api/v1/alerts/8/acknowledge': (init?: RequestInit) => { posted = JSON.parse(String(init?.body)); return Promise.resolve(new Response(null, { status: 204 })) } })
  render(<MonitoringPage me={me('analyst')} onSessionEnded={() => undefined} />)
  const table = await screen.findByRole('table', { name: 'Changes' })
  expect(within(table).getByText('Page version aaaaaaaa')).toBeTruthy()
  expect(within(table).queryByRole('textbox')).toBeNull()
  fireEvent.click(within(table).getByRole('button', { name: 'Add a note' }))
  fireEvent.change(within(table).getByLabelText('Note about festival-deals-shop.test'), { target: { value: 'SYNTHETIC note' } })
  fireEvent.click(within(table).getByRole('button', { name: 'Mark as seen' }))
  await vi.waitFor(() => expect(posted).toEqual({ note: 'SYNTHETIC note' }))
})
