// Stage 5 (DECISIONS C57): calls behind the Websites list, the website profile and the Identifiers explorer.
// Same rules as api.ts: anything that is not a well-formed answer counts as an error, never as a result.
import { request, toCall, type Call } from './api'

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)
const num = (x: unknown): x is number => typeof x === 'number'
const str = (x: unknown): x is string => typeof x === 'string'
const arr = (x: unknown): x is unknown[] => Array.isArray(x)

const qs = (params: Record<string, string | number | boolean | null | undefined>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export type Level = 'critical' | 'high' | 'medium' | 'low'
export interface SiteScore {
  level: Level | null
  red_flag_pct: string | null
  pct_label: string
  coverage_pct: string | null
  payment_risk_pct: string | null
  red_flags: number
  evaluated_criteria: number
  applicable_criteria: number
  computed_at?: string
}

// ---------------------------------------------------------------- the list (B6)

export const LEVEL_FILTERS = ['critical', 'high', 'medium', 'low', 'not_scored'] as const
export const STATUSES = ['blacklisted', 'previously_actioned', 'under_monitoring', 'previously_reported',
  'whitelisted_benign', 'new'] as const
export const BLACKLISTS = ['confirmed_blacklisted', 'reported', 'suspected', 'not_found', 'unknown'] as const
export const VISITS = ['none', 'waiting', 'success', 'page_unavailable', 'login_required', 'private_profile',
  'account_suspended', 'access_denied', 'captcha_bot_protection', 'geo_blocked', 'timeout', 'domain_expired',
  'dns_resolution_failure', 'blocked_by_safety_guard', 'skipped_allow_listed', 'not_attempted_offline', 'error_other'] as const
export const REVIEWS = ['to_decide', 'to_approve', 'done'] as const
export const SORTS = ['risk', 'complaints', 'newest', 'name'] as const
export const SITES_PAGE = 50

export interface SiteRow {
  name: string
  id: number
  addresses: number
  other_names: string[]
  complaints: number
  records: number
  review: { to_decide: number; to_approve: number; done: number }
  first_at: string | null
  last_at: string | null
  score: SiteScore | null
  status: string
  blacklist: string
  visit: { outcome: string | null; at: string | null; waiting: boolean }
  watching: boolean
  ai_type: { code: string; confidence: string | null; label_ps: string | null; label_ta: string | null } | null
}
export interface SiteList { total: number; offset: number; limit: number; websites: SiteRow[] }
export interface SiteFilters {
  find?: string
  level?: string
  status?: string
  blacklist?: string
  visit?: string
  review?: string
  watching?: string
  sort?: string
  offset?: number
}

const isSiteRow = (x: unknown): x is SiteRow =>
  obj(x) && str(x.name) && num(x.id) && num(x.complaints) && obj(x.review) && obj(x.visit) && str(x.status) &&
  str(x.blacklist) && (x.score === null || obj(x.score))
const isSiteList = (x: unknown): x is SiteList => obj(x) && num(x.total) && arr(x.websites) && x.websites.every(isSiteRow)

export async function getSites(f: SiteFilters): Promise<Call<SiteList>> {
  return toCall(await request('GET', `/api/v1/websites${qs({ ...f, limit: SITES_PAGE })}`), 200, isSiteList)
}

// ---------------------------------------------------------------- one website

export interface Address {
  id: number
  type: 'url' | 'domain'
  value: string
  status: string
  records: number
  score: SiteScore | null
  visit: { outcome: string | null; at: string | null }
}
export interface SiteRecord {
  id: number
  ncrp_ack_no: string
  revision_id: number
  address: { id: number; value: string }
  step: 'to_decide' | 'to_approve' | 'done'
  state: string
  created_at: string
  batch_id: number | null
}
export interface HistoryLine {
  kind: 'visit' | 'score' | 'lookup' | 'blacklist' | 'decision' | 'approval' | 'change' | 'bundle' | 'notice'
  at: string | null
  address_id: number | null
  record_id: number | null
  value: string | null
  by: string | null
  remark: string | null
}
export interface Site {
  website: {
    name: string
    status: string
    addresses: number
    watching: { target_id: number; tier: string } | null
    campaign: { id: number; code: string; status: string } | null
  }
  addresses: Address[]
  records: SiteRecord[]
  ai: {
    record_id: number
    website_types: { code: string; confidence: string }[]
    fraud_types: { code: string; confidence: string }[]
    at: string
    model: string | null
    prompt_version: string | null
  } | null
  history: HistoryLine[]
}
const isSite = (x: unknown): x is Site =>
  obj(x) && obj(x.website) && str(x.website.name) && arr(x.addresses) && x.addresses.every((a) => obj(a) && num(a.id) && str(a.value)) &&
  arr(x.records) && arr(x.history)

export async function getSite(id: number): Promise<Call<Site>> {
  return toCall(await request('GET', `/api/v1/websites/${id}`), 200, isSite)
}

// ---------------------------------------------------------------- links (B7)

export interface Proof { source?: string; value?: string; [k: string]: unknown }
export interface Link {
  type: string
  strength: 'strong' | 'weak'
  label_en: string
  label_ta: string
  other: { id: number; name: string }
  proof_here: Proof | null
  proof_other: Proof | null
  first_seen_at: string | null
  last_seen_at: string | null
}
const isLinks = (x: unknown): x is { website: string; links: Link[] } =>
  obj(x) && str(x.website) && arr(x.links) &&
  x.links.every((l) => obj(l) && str(l.type) && (l.strength === 'strong' || l.strength === 'weak') && obj(l.other))

export async function getLinks(id: number): Promise<Call<{ website: string; links: Link[] }>> {
  return toCall(await request('GET', `/api/v1/websites/${id}/links`), 200, isLinks)
}

// ---------------------------------------------------------------- identifiers (B5)

export const IDS_PAGE = 50
export interface IdRow {
  id: number
  type: string
  value: string
  display: string
  first_seen_at: string | null
  last_seen_at: string | null
  complaints: number
  sightings: number
  status: string
}
export interface IdList { total: number; types: { type: string; count: number }[]; indicators: IdRow[] }
const isIdList = (x: unknown): x is IdList =>
  obj(x) && num(x.total) && arr(x.types) && arr(x.indicators) && x.indicators.every((i) => obj(i) && num(i.id) && str(i.value))

export async function getIds(f: { type?: string; find?: string; repeated?: boolean; sort?: string; offset?: number }): Promise<Call<IdList>> {
  return toCall(await request('GET', `/api/v1/indicators${qs({ ...f, repeated: f.repeated || undefined, limit: IDS_PAGE })}`), 200, isIdList)
}

export interface Sighting {
  id: number
  ncrp_ack_no: string
  revision_id: number
  source_field: string
  extractor: string
  rule: string | null
  rules_version: string
  role: string | null
  found_at: string
  batch_id: number | null
  officer: { action: string; at: string; by: string | null } | null
}
export interface Sightings { indicator: { id: number; type: string; value: string; display: string }; total: number; sightings: Sighting[] }
const isSightings = (x: unknown): x is Sightings =>
  obj(x) && obj(x.indicator) && num(x.total) && arr(x.sightings) && x.sightings.every((s) => obj(s) && num(s.id))

export async function getSightings(id: number, offset: number): Promise<Call<Sightings>> {
  return toCall(await request('GET', `/api/v1/indicators/${id}/sightings${qs({ offset, limit: IDS_PAGE })}`), 200, isSightings)
}
