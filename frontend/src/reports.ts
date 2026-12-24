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
