// F30 (DECISIONS C68): calls for complaint reports. Same rules as api.ts: anything that is not a well-formed answer counts
// as an error, never as a result.
import { request, toCall, type Call } from './api'

export type ReportState = 'queued' | 'building' | 'rendering' | 'ready' | 'failed' | 'cancelled'
export type ReportLanguage = 'en' | 'ta'
export interface ReportChoice { language: ReportLanguage; include_narrative: boolean; include_screenshots: boolean; full_links: boolean }
export interface Report {
  id: number
  ref_no: string
  revision_id: number
  ack_no: string
  language: ReportLanguage
  options: Partial<Omit<ReportChoice, 'language'>>
  officers_only: boolean
  state: ReportState
  error: string | null
  warnings: string[]
  pdf_sha256: string | null
  pdf_size: number | null
  pages: number | null
  created_by: string
  created_at: string
  mine: boolean
  can_download: boolean
}

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)
const STATES = ['queued', 'building', 'rendering', 'ready', 'failed', 'cancelled']
const isReport = (x: unknown): x is Report =>
  obj(x) && typeof x.id === 'number' && typeof x.ref_no === 'string' && typeof x.revision_id === 'number' && typeof x.ack_no === 'string' &&
  STATES.includes(x.state as string) && Array.isArray(x.warnings) && typeof x.can_download === 'boolean' && typeof x.mine === 'boolean' &&
  (x.state !== 'ready' || (typeof x.pdf_sha256 === 'string' && typeof x.pdf_size === 'number'))
const isList = (x: unknown): x is { reports: Report[] } => obj(x) && Array.isArray(x.reports) && x.reports.every(isReport)

export const isOpen = (s: ReportState) => s === 'queued' || s === 'building' || s === 'rendering'
export const pdfUrl = (id: number) => `/api/v1/reports/${id}/pdf`

/** 201 = a new report; 200 = the same one again (a double click). */
export async function askReport(revision: number, choice: ReportChoice): Promise<Call<Report>> {
  const a = await request('POST', `/api/v1/revisions/${revision}/reports`, choice)
  return toCall(a, a?.status === 200 ? 200 : 201, isReport)
}
export async function getReport(id: number): Promise<Call<Report>> {
  return toCall(await request('GET', `/api/v1/reports/${id}`), 200, isReport)
}
export async function cancelReport(id: number): Promise<Call<Report>> {
  return toCall(await request('POST', `/api/v1/reports/${id}/cancel`), 200, isReport)
}
export async function getReportsOf(revision: number): Promise<Call<{ reports: Report[] }>> {
  return toCall(await request('GET', `/api/v1/revisions/${revision}/reports`), 200, isList)
}
export async function getNewestReports(limit: number): Promise<Call<{ reports: Report[] }>> {
  return toCall(await request('GET', `/api/v1/reports?limit=${limit}`), 200, isList)
}

// ---------------------------------------------------------------- every report of a list (F30b, DECISIONS C69)

/** The newest report the signed-in person made of the latest version of a complaint. */
export interface LatestReport { id: number; state: ReportState; created_at: string }
export const isLatest = (x: unknown): x is LatestReport | null =>
  x === null || (obj(x) && typeof x.id === 'number' && STATES.includes(x.state as string))

export interface ReportBatch {
  id: number
  ref_no: string
  state: 'running' | 'done' | 'cancelled'
  total: number
  options: Partial<ReportChoice>
  created_by: string
  created_at: string
  ready: number
  failed: number
  cancelled: number
  failures: { ack_no: string; error: string }[]
  can_download: boolean
}
const COUNTS = ['id', 'total', 'ready', 'failed', 'cancelled']
export const isBatch = (x: unknown): x is ReportBatch =>
  obj(x) && COUNTS.every((k) => typeof x[k] === 'number') && ['running', 'done', 'cancelled'].includes(x.state as string) &&
  typeof x.can_download === 'boolean' && Array.isArray(x.failures) && x.failures.every((f) => obj(f) && typeof f.ack_no === 'string')
const isBatches = (x: unknown): x is { batches: ReportBatch[] } => obj(x) && Array.isArray(x.batches) && x.batches.every(isBatch)

/** The filters of the complaints list, and the number the officer saw: the server refuses when it counts another one. */
export interface ListFilter { show: string; batch?: string; find?: string; high?: boolean; risk?: string; money?: string; about?: string; date_from?: string; date_to?: string; sort?: string }
export async function askAllReports(f: ListFilter, expected: number, choice: ReportChoice): Promise<Call<ReportBatch>> {
  const { show: _show, batch: _batch, find: _find, high: _high, ...narrow } = f
  const a = await request('POST', '/api/v1/report-batches', { ...narrow,
    show: f.show, ...(f.batch ? { batch_id: Number(f.batch) } : {}), ...(f.find ? { find: f.find } : {}), ...(f.high ? { high: true } : {}), expected, ...choice })
  return toCall(a, a?.status === 200 ? 200 : 201, isBatch)
}
export async function cancelBatch(id: number): Promise<Call<ReportBatch>> {
  return toCall(await request('POST', `/api/v1/report-batches/${id}/cancel`), 200, isBatch)
}
export async function getBatches(limit: number, mine = false): Promise<Call<{ batches: ReportBatch[] }>> {
  return toCall(await request('GET', `/api/v1/report-batches?${mine ? 'mine=true&' : ''}limit=${limit}`), 200, isBatches)
}
export const zipUrl = (id: number) => `/api/v1/report-batches/${id}/zip`
export const saveZip = (id: number) => press(zipUrl(id), { download: '' })

/** The PDF route answers with "save this file", so a plain link never shows it. This reads it and shows it in a new tab. */
export async function showPdf(id: number): Promise<boolean> {
  try {
    const r = await fetch(pdfUrl(id), { cache: 'no-store', credentials: 'same-origin' })
    if (!r.ok) return false
    const url = URL.createObjectURL(new Blob([await r.arrayBuffer()], { type: 'application/pdf' }))
    press(url, { target: '_blank', rel: 'noopener' })
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
    return true
  } catch {
    return false
  }
}

export const savePdf = (id: number) => press(pdfUrl(id), { download: '' })

function press(href: string, extra: Partial<HTMLAnchorElement>) {
  const a = Object.assign(document.createElement('a'), { href, ...extra })
  document.body.append(a)
  a.click()
  a.remove()
}
