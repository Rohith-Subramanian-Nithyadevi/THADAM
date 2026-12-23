// F21: the 24-field record on screen and the export links. Everything here is SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import { exportUrl } from '../cases'
import OutputTab from '../pages/OutputTab'
import { serve } from './fixtures'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

it('shows the PS fields in order as text, with the action, its reason and that a person decides', async () => {
  serve(fetchMock, { 'GET /api/v1/records/3/output': [{ synthetic: true, action: { value: 'Verify', rule: 5, reason: 'Medium risk.' },
    fields: [{ name: 'Complaint ID', value: 'SYNTHETIC-1' }, { name: 'URL', value: 'https://scam.test/<b>' }, { name: 'Blacklist Status', value: 'Unknown' }, { name: 'Reviewer Remarks', value: '' }] }, 200] })
  render(<OutputTab record={3} onSessionEnded={() => undefined} />)
  const table = await screen.findByRole('table', { name: 'Consolidated record' })
  expect(within(table).getAllByRole('rowheader').map((h) => h.textContent)).toEqual(['Complaint ID', 'URL', 'Blacklist Status', 'Reviewer Remarks'])
  expect(within(table).getByText('https://scam.test/<b>')).toBeTruthy()
  expect(within(table).queryByRole('link')).toBeNull() // a website address is never a link
  expect(within(table).getByText('Unknown')).toBeTruthy()
  expect(screen.getByText(/Action recommended: Verify/)).toBeTruthy()
  expect(screen.getByText(/Medium risk. This is advice; a person decides./)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Download Excel' }).getAttribute('href')).toBe('/api/v1/output-records.xlsx?record_id=3')
})

it('the list export uses the filters of the list', () => {
  expect(exportUrl('csv', { step: 'to_approve', level: 'high', find: ' shop & co ' })).toBe('/api/v1/output-records.csv?step=to_approve&level=high&find=shop+%26+co')
  expect(exportUrl('xlsx', { step: 'all', level: '', find: '' })).toBe('/api/v1/output-records.xlsx?step=all')
})

it('in Tamil the PS names stay as they are, with their meaning under them, and the reason is Tamil', async () => {
  await i18n.changeLanguage('ta')
  serve(fetchMock, { 'GET /api/v1/records/3/output': [{ synthetic: true, action: { value: 'Verify', rule: 5, reason: 'Medium risk.', reason_ta: 'நடுத்தர ஆபத்து.' },
    fields: [{ name: 'Complaint ID', value: 'SYNTHETIC-1' }] }, 200] })
  render(<OutputTab record={3} onSessionEnded={() => undefined} />)
  expect((await screen.findByRole('rowheader')).textContent).toBe('Complaint IDபுகார் எண்')
  expect(screen.getByText(/நடுத்தர ஆபத்து\./)).toBeTruthy()
  expect(screen.queryByText(/Medium risk/)).toBeNull()
})
