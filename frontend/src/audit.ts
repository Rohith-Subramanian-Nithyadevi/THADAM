// F29: calls and shapes for the audit log screen (Auditor, Admin) and the all-notices list.
import { request, toCall, type Call } from './api'
import type { NoticeRow } from './cases'

export type AuditEvent = { seq: number; occurred_at: string; actor: string | null; actor_kind: 'user' | 'system'; action: string; entity_type: string; entity_id: string; payload: unknown; event_hash: string }
export type AuditPage = { events: AuditEvent[]; older: number | null; total: number }
export type ChainCheck = { valid: boolean; checked: number; first_broken_seq: number | null; problem: string | null }
export type Filter = { action: string; entity_type: string; entity_id: string; actor: string }

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object'
const query = (f: Filter, before?: number | null) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(f)) if (v.trim()) p.set(k, v.trim())
  if (before) p.set('before_seq', String(before))
  const s = p.toString()
  return s ? `?${s}` : ''
}
export const readAudit = async (f: Filter, before?: number | null): Promise<Call<AuditPage>> =>
  toCall(await request('GET', `/api/v1/audit/events${query(f, before)}`), 200, (x: unknown): x is AuditPage => obj(x) && Array.isArray(x.events))
export const checkChain = async (): Promise<Call<ChainCheck>> =>
  toCall(await request('POST', '/api/v1/audit/verify'), 200, (x: unknown): x is ChainCheck => obj(x) && typeof x.valid === 'boolean')
export const auditCsvUrl = (f: Filter) => `/api/v1/audit/events.csv${query(f)}`

export type NoticeListRow = NoticeRow & { template: string; records: { record_id: number; bundle_id: number; still_current: boolean; ack_no?: string; website?: string }[] }
export const allNotices = async (): Promise<Call<{ notices: NoticeListRow[] }>> =>
  toCall(await request('GET', '/api/v1/notices'), 200, (x: unknown): x is { notices: NoticeListRow[] } => obj(x) && Array.isArray(x.notices))
