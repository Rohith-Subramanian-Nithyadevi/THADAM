// Stage 7 (DECISIONS C59): calls behind Today (B4), the global search (B8) and the Reference lists (B9).
// Same rules as api.ts: anything that is not a well-formed answer counts as an error, never as a result.
import { request, toCall, type Call } from './api'

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)
const num = (x: unknown): x is number => typeof x === 'number'
const str = (x: unknown): x is string => typeof x === 'string'
const arr = (x: unknown): x is unknown[] => Array.isArray(x)
const counts = (x: unknown): x is Record<string, number> => obj(x) && Object.values(x).every(num)

// ---------------------------------------------------------------- Today (B4)

export interface Visits { since: string; succeeded: number; failed: number; by_outcome: Record<string, number> }
export interface RecentBatch {
  id: number
  file_name: string
  state: string
  rows: number
  ok: number
  quarantined: number
  errors: number
  uploaded_at: string
  completed_at: string | null
  synthetic: boolean
}
/** What each role needs first (backend app/desk.py). */
export interface NextComplaint {
  record_id: number; revision_id: number; ack_no: string; category: string | null; sub_category: string | null
  amount: string | null; complaint_at: string | null; incident_at: string | null; district: string | null
  website: string; level: 'low' | 'medium' | 'high' | 'critical' | null; returned: boolean
}
export interface AnalystDesk { complaints: number; returned: number; further: number; next: NextComplaint[]; shared: { type: string; others: number } | null }
export interface WaitingApproval {
  record_id: number; revision_id: number; website: string; decided_by: string; state: string; type_ps: string | null; type_ta: string | null
  decided_at: string; level: NextComplaint['level']
}
export interface ReviewerDesk {
  can_approve: number; own_waiting: number; high: number; approvals: WaitingApproval[]; rule_drafts: number
  growing: { id: number; code: string; added: number; websites: number }[]
}
export interface AuditorDesk {
  chain: { at: string; valid: boolean; checked: number } | null
  week: { decisions: number; approvals: number; text_opened: number; refused: number; failed_sign_ins: number }
  most_opened: { name: string; count: number } | null
  bundles: { id: number; record_id: number; created_at: string; website: string }[]
}
export interface CaseDashboard {
  view: 'cases'
  read_at: string
  ai: { waiting: number }
  visits: Visits
  review: {
    to_decide: number; to_approve: number; returned: number; further: number; done: number; all: number
    to_decide_by_level: Record<'critical' | 'high' | 'medium' | 'low' | 'not_scored', number>
  }
  monitoring: { open_alerts: number; by_level: Record<'high' | 'medium' | 'low', number>; watched: number; next_check_at: string | null }
  notices: { waiting_approval: number }
  batches: RecentBatch[]
  desk: AnalystDesk | ReviewerDesk | AuditorDesk
}
export interface SystemDashboard {
  view: 'system'
  read_at: string
  ai: { waiting: number }
  visits: Visits
  batches: { by_state: Record<string, number>; last: { state: string; uploaded_at: string } | null }
  desk: { accounts: { locked: number; not_set_up: number }; mode_since: string | null }
}
export type Dashboard = CaseDashboard | SystemDashboard

const isVisits = (v: unknown): v is Visits =>
  obj(v) && str(v.since) && num(v.succeeded) && num(v.failed) && counts(v.by_outcome)

const isBatch = (b: unknown): b is RecentBatch =>
  obj(b) && num(b.id) && str(b.file_name) && str(b.state) && num(b.rows) && str(b.uploaded_at)

const isDesk = (d: unknown): boolean => obj(d) && (
  (num(d.complaints) && num(d.returned) && num(d.further) && arr(d.next) && d.next.every((c) => obj(c) && num(c.record_id) && str(c.website)))
  || (num(d.can_approve) && num(d.high) && num(d.rule_drafts) && arr(d.growing) && arr(d.approvals) && d.approvals.every((a) => obj(a) && num(a.record_id)))
  || (counts(d.week) && arr(d.bundles)))

const isDashboard = (x: unknown): x is Dashboard => {
  if (!obj(x) || !str(x.read_at) || !obj(x.ai) || !num(x.ai.waiting) || !isVisits(x.visits)) return false
  if (x.view === 'system') return obj(x.batches) && counts(x.batches.by_state) && obj(x.desk) && counts(x.desk.accounts)
  if (x.view !== 'cases') return false
  const r = x.review
  const m = x.monitoring
  return obj(r) && num(r.to_decide) && num(r.to_approve) && num(r.returned) && num(r.further) && counts(r.to_decide_by_level)
    && obj(m) && num(m.open_alerts) && counts(m.by_level) && num(m.watched)
    && obj(x.notices) && num(x.notices.waiting_approval) && arr(x.batches) && x.batches.every(isBatch) && isDesk(x.desk)
}

export async function getDashboard(): Promise<Call<Dashboard>> {
  return toCall(await request('GET', '/api/v1/dashboard'), 200, isDashboard)
}

// ---------------------------------------------------------------- search (B8)

export const SEARCH_GROUPS = ['complaints', 'websites', 'identifiers', 'notices', 'campaigns'] as const
export type SearchGroup = (typeof SEARCH_GROUPS)[number]
export interface ComplaintHit { ncrp_ack_no: string; revision_id: number | null; synthetic: boolean }
export interface IndicatorHit { id: number; type: string; value: string }
export interface NoticeHit { id: number; ref_no: string }
export interface CampaignHit { id: number; code: string; status: string; website: string | null }
export interface SearchResult {
  q: string
  groups: {
    complaints: { total: number; hits: ComplaintHit[] }
    websites: { total: number; hits: IndicatorHit[] }
    identifiers: { total: number; hits: IndicatorHit[] }
    notices: { total: number; hits: NoticeHit[] }
    campaigns: { total: number; hits: CampaignHit[] }
  }
}

const isSearch = (x: unknown): x is SearchResult =>
  obj(x) && str(x.q) && obj(x.groups)
  && SEARCH_GROUPS.every((g) => { const v = (x.groups as Record<string, unknown>)[g]; return obj(v) && num(v.total) && arr(v.hits) })

export const SEARCH_MIN = 2
export const SEARCH_MAX = 200

export async function searchAll(q: string): Promise<Call<SearchResult>> {
  return toCall(await request('GET', `/api/v1/search?q=${encodeURIComponent(q)}`), 200, isSearch)
}

// ---------------------------------------------------------------- reference lists (B9)

export interface Reference {
  website_types: { code: string; label_ps: string; label_ta: string; official: boolean; active: boolean }[]
  fraud_categories: { code: string; label: string; label_ta: string; placeholder: boolean }[]
  fraud_types: { code: string; category: string | null; label: string; label_ta: string; placeholder: boolean; active: boolean }[]
  payment_modes: { code: string; label_ps: string; label_ta: string }[]
  link_types: { code: string; strength: 'strong' | 'weak'; description_en: string; description_ta: string }[]
  status_order: { status: string; rank: number }[]
  visit_outcomes: { code: string; sort: number }[]
  change_types: { code: string; name_en: string; name_ta: string; level: 'high' | 'medium' | 'low'; placeholder: boolean }[]
  brands: { name: string; sector: string; domains: string[]; keywords: string[]; synthetic: boolean; active: boolean }[]
  allow_list: { domain: string; brand: string | null; source: string; synthetic: boolean; active: boolean }[]
}

const LISTS = ['website_types', 'fraud_categories', 'fraud_types', 'payment_modes', 'link_types', 'status_order',
  'visit_outcomes', 'change_types', 'brands', 'allow_list'] as const

const isReference = (x: unknown): x is Reference => obj(x) && LISTS.every((k) => arr(x[k]) && (x[k] as unknown[]).every(obj))

export async function getReference(): Promise<Call<Reference>> {
  return toCall(await request('GET', '/api/v1/config/reference'), 200, isReference)
}
