// The complaints list (redesign part 2). Same rule as api.ts: an answer that is not well formed is an error, never a result.
import { request, toCall, type Call } from './api'
import type { ReviewState } from './cases'
import { isBatch, isLatest, type LatestReport, type ReportBatch } from './reports'

export const SHOWS = ['all', 'to_decide', 'returned', 'to_approve', 'further', 'done', 'no_website'] as const
export type Show = (typeof SHOWS)[number]
export type Level = 'critical' | 'high' | 'medium' | 'low'
export type ComplaintStatus = 'to_decide' | 'to_approve' | 'done' | 'no_website' | 'reading'
export const COMPLAINTS_PAGE = 25

export interface ComplaintSite {
  site: string
  /** null: too little was checked to say. Never "safe". */
  level: Level | null
  record_id: number
  step: 'to_decide' | 'to_approve' | 'done'
  /** false: the records behind this website were decided differently. */
  same: boolean
  records: { id: number; website_id: number; value: string; state: ReviewState }[]
}
export interface ComplaintRow {
  id: number
  revision_id: number
  /** A report is always made of this one, also when the row shows an older version (F30b). */
  latest_revision_id: number
  has_text: boolean
  latest_report: LatestReport | null
  ack_no: string
  file_name: string
  number: number
  row_no: number
  status: ComplaintStatus
  returned: boolean
  further: boolean
  category: string | null
  sub_category: string | null
  amount: string | null
  complaint_at: string | null
  websites: ComplaintSite[]
}
export interface ComplaintList {
  counts: Record<Show, number>
  complaints: ComplaintRow[]
  /** The most reports "Generate all reports" makes at a time, and this person's newest such batch. */
  report_limit: number
  report_batch: ReportBatch | null
}

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)
const isRow = (x: unknown): x is ComplaintRow =>
  obj(x) && typeof x.id === 'number' && typeof x.revision_id === 'number' && typeof x.ack_no === 'string' &&
  typeof x.number === 'number' && typeof x.status === 'string' && typeof x.latest_revision_id === 'number' && isLatest(x.latest_report) && Array.isArray(x.websites) &&
  x.websites.every((w) => obj(w) && typeof w.site === 'string' && (w.level === null || typeof w.level === 'string'))
const isList = (x: unknown): x is ComplaintList => {
  if (!obj(x) || !obj(x.counts) || !Array.isArray(x.complaints) || typeof x.report_limit !== 'number' || !(x.report_batch === null || isBatch(x.report_batch))) return false
  const counts = x.counts
  return SHOWS.every((k) => typeof counts[k] === 'number') && x.complaints.every(isRow)
}

export async function getComplaints(f: { show: Show; batch?: string; find?: string; high?: boolean; offset: number }): Promise<Call<ComplaintList>> {
  const p = new URLSearchParams({ show: f.show, offset: String(f.offset), limit: String(COMPLAINTS_PAGE) })
  if (f.batch) p.set('batch_id', f.batch)
  if (f.find) p.set('find', f.find)
  if (f.high) p.set('high', 'true')
  return toCall(await request('GET', `/api/v1/complaints?${p}`), 200, isList)
}

const isSites = (x: unknown): x is { websites: ComplaintSite[] } =>
  obj(x) && Array.isArray(x.websites) && x.websites.every((w) => obj(w) && typeof w.site === 'string' && Array.isArray(w.records) && w.records.length > 0)
export async function getComplaintSites(id: number): Promise<Call<{ websites: ComplaintSite[] }>> {
  return toCall(await request('GET', `/api/v1/complaints/${id}/websites`), 200, isSites)
}

const stored = (x: unknown): x is { records: unknown[] } => obj(x) && Array.isArray(x.records)
/** One decision for every record of the website, or none of them. */
export async function decideSite(complaint: number, record: number, body: Record<string, unknown>): Promise<Call<unknown>> {
  return toCall(await request('POST', `/api/v1/complaints/${complaint}/websites/${record}/decision`, body), 201, stored)
}
export async function approveSite(complaint: number, record: number, decision: 'approved' | 'returned', remark?: string): Promise<Call<unknown>> {
  return toCall(await request('POST', `/api/v1/complaints/${complaint}/websites/${record}/approval`,
    { decision, ...(remark ? { remark } : {}) }), 201, stored)
}

export const APPROVALS_PAGE = 25
/** One website whose decision waits for a second officer. */
export interface WaitingDecision {
  record_id: number; complaint_id: number; revision_id: number; ack_no: string; website: string; records: number
  /** This Reviewer took part in the decision, so another Reviewer must approve it. */
  own: boolean
  decided_by: string; state: ReviewState; type_ps: string | null; type_ta: string | null; decided_at: string
  remarks: string | null; level: Level | null
}
export interface Approvals { can_approve: number; own_waiting: number; approvals: WaitingDecision[] }
const isApprovals = (x: unknown): x is Approvals =>
  obj(x) && typeof x.can_approve === 'number' && typeof x.own_waiting === 'number' && Array.isArray(x.approvals) &&
  x.approvals.every((a) => obj(a) && typeof a.record_id === 'number' && typeof a.complaint_id === 'number' && typeof a.website === 'string' && typeof a.own === 'boolean')
export async function getApprovals(offset: number): Promise<Call<Approvals>> {
  return toCall(await request('GET', `/api/v1/approvals?offset=${offset}&limit=${APPROVALS_PAGE}`), 200, isApprovals)
}
