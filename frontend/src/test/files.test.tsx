// Complaints, the first page: one line per Excel file (C74). All data SYNTHETIC.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { HEALTHY, ME_ANALYST, ME_AUDITOR, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const file = (id: number, extra: Record<string, unknown> = {}) => ({
  id, file_name: `SYNTHETIC_${id}.xlsx`, uploaded_at: '2026-12-30T05:35:00+00:00', uploaded_by: 'SYNTHETIC Analyst One', state: 'completed', is_synthetic: true,
  layout_known: false, rows: 25, not_saved: 0, complaints: 25, to_decide: 0, to_approve: 0, done: 25, no_website: 0, reading: 0, high: 0, ...extra })
const FILES = [
  file(6, { to_decide: 22, done: 0, no_website: 3, high: 7 }), file(5, { complaints: 40, done: 40 }), file(4, { state: 'processing', complaints: 0, done: 0 }),
  file(3, { state: 'mapping_required', complaints: 0, done: 0 }), file(2, { state: 'failed', complaints: 0, done: 0 }), file(1, { to_approve: 1, done: 24 }),
]
const answer = (files: unknown[], total = files.length) => ({ all: { complaints: 75, to_decide: 22, high: 7 }, total, files,
  counts: { all: total, left: 5 }, months: ['2026-12', '2026-11'] })
const LEFT = 'GET /api/v1/complaint-files?limit=25&show=left'
const EVERY = 'GET /api/v1/complaint-files?limit=25'

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/complaints')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const open = async (me: unknown = ME_ANALYST, extra: Record<string, Reply> = {}) => {
  serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [HEALTHY, 200], [LEFT]: [answer(FILES), 200], [EVERY]: [answer(FILES), 200], ...extra })
  render(<App />)
}
const link = (row: HTMLElement) => within(row).getByRole('link').getAttribute('href')
const words = (row: HTMLElement) => Array.from(row.children, (c) => c.textContent)
const lines = async () => within(await screen.findByRole('table', { name: 'Excel files' })).getAllByRole('row').slice(1)
const where = () => window.location.pathname + window.location.search

it('shows "All complaints" first, then one line per file with what is left to do', async () => {
  await open()
  const [all, six, five, four, three, two, one] = await lines()
  expect(words(all)).toEqual(['', 'All complaints', '75', '22', '7', ''])
  expect(link(all)).toBe('/complaints?file=all')
  expect(words(six)).toEqual(['30 Dec 2026', 'SYNTHETIC_6.xlsx', '25', '22', '7', 'To decide'])
  expect(link(six)).toBe('/complaints?file=6')
  expect(words(five)[5]).toBe('Finished')
  // A file still being read, waiting for its columns, stopped or waiting for approval is never "finished".
  expect(words(four)[5]).toBe('Reading the file…')
  expect(link(three)).toBe('/intake?match=3')
  expect(words(two)[5]).toBe('This file could not be read')
  expect(link(two)).toBe('/intake/2?tab=rows')
  expect(words(one)[5]).toBe('1 waiting for approval')
})

it('an officer starts with the work left, and the month or "All files" asks the server for the others', async () => {
  await open(ME_ANALYST, { 'GET /api/v1/complaint-files?limit=25&month=2026-11': [answer([FILES[1]]), 200], [LEFT]: [{ ...answer([]), counts: { all: 6, left: 0 } }, 200] })
  expect(await screen.findByText('No work left.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Work left (0)' }).getAttribute('aria-pressed')).toBe('true')
  await userEvent.click(screen.getByRole('button', { name: /^All files/ }))
  await waitFor(async () => expect(await lines()).toHaveLength(7))
  expect(where()).toBe('/complaints?list=all')
  await userEvent.selectOptions(screen.getByLabelText('Month of upload'), 'Nov 2026')
  await waitFor(async () => expect(await lines()).toHaveLength(2))                         // finished files of that month are found too
  expect(where()).toBe('/complaints?month=2026-11')
})

it('a line opens the table of its file, and the link beside the title returns to the files', async () => {
  const counts = { all: 25, to_decide: 22, returned: 0, to_approve: 0, further: 0, done: 0, no_website: 3 }
  const row = { id: 1, revision_id: 11, latest_revision_id: 11, has_text: true, latest_report: null, ack_no: 'SYNTHETIC-1', batch_id: 6, file_name: 'SYNTHETIC_6.xlsx',
    number: 1, row_no: 2, status: 'to_decide', returned: false, further: false, category: 'Fraud', sub_category: null, amount: null, complaint_at: null, websites: [] }
  await open(ME_ANALYST, {
    'GET /api/v1/complaint-files?limit=1&batch_id=6': [answer([{ ...FILES[0], not_saved: 2 }]), 200],
    'GET /api/v1/complaints?show=all&offset=0&limit=25&batch_id=6': [{ counts, offset: 0, limit: 25, report_limit: 100, report_batch: null, complaints: [row] }, 200] })
  await userEvent.click(within((await lines())[1]).getByRole('link'))
  expect(where()).toBe('/complaints?file=6')
  expect(await screen.findByRole('heading', { level: 1, name: 'SYNTHETIC_6.xlsx' })).toBeTruthy()
  const table = await screen.findByRole('table', { name: 'Complaints' })
  expect(within(table).queryByRole('columnheader', { name: 'Excel file' })).toBeNull()     // the title says it already
  expect(screen.getByRole('link', { name: '2 rows were not saved' }).getAttribute('href')).toBe('/intake/6?tab=rows')
  await userEvent.click(screen.getByRole('link', { name: 'All Excel files' }))
  expect(await lines()).toHaveLength(7)
})

it('searches by file name on the server and says when nothing fits', async () => {
  await open(ME_ANALYST, { 'GET /api/v1/complaint-files?limit=25&find=zzz': [answer([], 0), 200] })
  await lines()
  await userEvent.type(screen.getByRole('searchbox', { name: 'Search for a file' }), 'zzz')
  expect(await screen.findByText('No file fits this choice.')).toBeTruthy()
  expect(where()).toBe('/complaints?name=zzz')
  expect(await lines()).toHaveLength(1)                                                    // "All complaints" stays
})

it('shows 25 files, then more when asked', async () => {
  const many = Array.from({ length: 27 }, (_, i) => file(100 - i))
  await open(ME_ANALYST, { [LEFT]: [answer(many.slice(0, 25), 27), 200], 'GET /api/v1/complaint-files?limit=50&show=left': [answer(many, 27), 200] })
  expect(await lines()).toHaveLength(26)
  await userEvent.click(screen.getByRole('button', { name: 'Show more files' }))
  await waitFor(async () => expect(await lines()).toHaveLength(28))
  expect(screen.queryByRole('button', { name: 'Show more files' })).toBeNull()
})

it('an Auditor opens the files to read, with no upload and no repair', async () => {
  await open(ME_AUDITOR)
  expect((await lines()).every((l) => link(l)!.startsWith('/complaints?file='))).toBe(true)
  expect(screen.getByRole('button', { name: /^All files/ }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.queryByRole('button', { name: 'Upload Excel file' })).toBeNull()
})

it('a link with a filter and no file still opens the table of every complaint', async () => {
  window.history.replaceState(null, '', '/complaints?show=to_decide')
  await open()
  expect(await screen.findByRole('heading', { level: 1, name: 'All complaints' })).toBeTruthy()
  expect(fetchMock.mock.calls.some((c) => String(c[0]).startsWith('/api/v1/complaint-files'))).toBe(false)
})

it('a failed answer is an error, not an empty page', async () => {
  await open(ME_ANALYST, { [LEFT]: [{ files: [] }, 200] })
  await waitFor(() => expect(screen.getByRole('alert')).toBeTruthy(), { timeout: 8000 })
  expect(screen.queryByText(/No Excel file yet/)).toBeNull()
}, 10000)
