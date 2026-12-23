// Stage 4 (DECISIONS C56): calls behind the batch views and the Complaint Intelligence layer. Same rules as api.ts:
// anything that is not a well-formed answer counts as an error, never as a result.
import { request, toCall, type Call } from './api'

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)
const num = (x: unknown): x is number => typeof x === 'number'
const str = (x: unknown): x is string => typeof x === 'string'
const strOrNull = (x: unknown): x is string | null => x === null || typeof x === 'string'

// ---------------------------------------------------------------- progress of one file (B3)

export type StageState = 'queued' | 'leased' | 'done' | 'failed' | 'dead' | null
export interface Progress {
  batch_id: number
  batch_state: string
  network_mode: string
  active: boolean
  steps: {
    rows: { total: number; done: number; quarantined: number; error: number; waiting: number }
    extracted: { total: number; done: number; nothing_found: number; waiting: number; state: StageState }
    roles: { total: number; labelled: number; needs_human: number; no_text: number; waiting: number; state: StageState }
    compared: { state: StageState; identifiers: number }
    visits: { websites: number; planned: number; waiting: number; done: number; failed: number; outcomes: Record<string, number> }
    lookups: { domains: number; planned: number; waiting: number; done: number; failed: number }
    scored: { websites: number; done: number; waiting: number; failed: number }
    suggestions: { records: number; done: number; abstained: number; waiting: number; decided_first?: number }
  }
}

const STEP_KEYS = ['rows', 'extracted', 'roles', 'compared', 'visits', 'lookups', 'scored', 'suggestions'] as const
const isProgress = (x: unknown): x is Progress =>
  obj(x) && num(x.batch_id) && typeof x.active === 'boolean' && obj(x.steps) &&
  STEP_KEYS.every((k) => obj((x.steps as Record<string, unknown>)[k]))

export async function getProgress(batchId: number): Promise<Call<Progress>> {
  return toCall(await request('GET', `/api/v1/batches/${batchId}/progress`), 200, isProgress)
}

// ---------------------------------------------------------------- complaints of one file (B2)

export const SHOWS = ['all', 'nothing_found', 'ai_unsure', 'waiting', 'new', 'updated', 'reviewed'] as const
export type Show = (typeof SHOWS)[number]
export const COMPLAINTS_PAGE = 50

export interface ComplaintRow {
  row_no: number
  revision_id: number
  ack_no: string
  kind: 'new' | 'updated' | 'unchanged'
  types: Record<string, number>
  total: number
  websites: number
  extracted: boolean
  role_pass: 'labelled' | 'needs_human' | 'no_text' | null
  seen_before: number
  reviewed: boolean
}
export interface ComplaintList { counts: Record<Show, number>; complaints: ComplaintRow[] }

const isRow = (x: unknown): x is ComplaintRow =>
  obj(x) && num(x.revision_id) && num(x.row_no) && str(x.ack_no) && obj(x.types) && num(x.total) && num(x.websites) &&
  typeof x.extracted === 'boolean'
const isList = (x: unknown): x is ComplaintList =>
  obj(x) && obj(x.counts) && Array.isArray(x.complaints) && x.complaints.every(isRow)

export async function getComplaints(batchId: number, show: Show, find: string, offset: number): Promise<Call<ComplaintList>> {
  const q = new URLSearchParams({ show, offset: String(offset), limit: String(COMPLAINTS_PAGE) })
  if (find.trim()) q.set('find', find.trim())
  return toCall(await request('GET', `/api/v1/batches/${batchId}/complaints?${q}`), 200, isList)
}

// ---------------------------------------------------------------- one complaint (B1)

export interface ComplaintDetails {
  revision_id: number
  complaint_id: number
  ack_no: string
  is_synthetic: boolean
  latest_revision_id: number
  complaint_at: string | null
  incident_at: string | null
  category: string | null
  sub_category: string | null
  sub_sub_category: string | null
  state: string | null
  district: string | null
  police_station: string | null
  complainant_mobile_mask: string | null
  amount: string | null
  amount_raw: string | null
  lost_money: boolean | null
  lost_crypto: boolean | null
  reported_by: string | null
  ncrp_status: string | null
  narrative_lang: string | null
  has_narrative: boolean
  saved_at: string
  batch_id: number
  file_name: string
  row_no: number
  first_seen: string | null
  revisions: { revision_id: number; saved_at: string; batch_id: number; file_name: string }[]
  records: { record_id: number; indicator_id: number; website: string }[]
}

const isDetails = (x: unknown): x is ComplaintDetails =>
  obj(x) && num(x.revision_id) && str(x.ack_no) && num(x.batch_id) && str(x.file_name) && Array.isArray(x.revisions) &&
  Array.isArray(x.records) && typeof x.has_narrative === 'boolean'

export async function getDetails(rev: number): Promise<Call<ComplaintDetails>> {
  return toCall(await request('GET', `/api/v1/revisions/${rev}/details`), 200, isDetails)
}

export interface SuspectDetails {
  fields: { field: string; value: string | null }[]
  suspects: Record<string, string | number | null>[]
  platforms: Record<string, string | number | null>[]
  payments: Record<string, string | number | null>[]
  crypto: Record<string, string | number | null>[]
  warning: string
}
const isSuspect = (x: unknown): x is SuspectDetails =>
  obj(x) && Array.isArray(x.fields) && x.fields.every((f) => obj(f) && str(f.field) && strOrNull(f.value)) &&
  Array.isArray(x.suspects) && Array.isArray(x.platforms) && Array.isArray(x.payments) && Array.isArray(x.crypto) &&
  str(x.warning)

export async function getSuspect(rev: number): Promise<Call<SuspectDetails>> {
  return toCall(await request('GET', `/api/v1/revisions/${rev}/suspect-details`), 200, isSuspect)
}

// ---------------------------------------------------------------- identifiers and officer marks (B10)

export const ROLES = ['scam_site', 'scam_contact', 'payment_destination', 'victim_own', 'legitimate_reference',
  'evidence_link', 'unknown'] as const
export type IdRole = (typeof ROLES)[number]
export const ADDABLE = ['url', 'domain', 'phone', 'whatsapp', 'email', 'upi_vpa', 'bank_account', 'ifsc', 'crypto_wallet',
  'payment_link', 'social_profile_url', 'telegram_handle', 'instagram_handle', 'facebook_profile'] as const

export interface Mark { action: 'confirm' | 'reject' | 'role' | 'add'; role: IdRole | null; reason: string | null; by: string | null; at: string }
export interface Identifier {
  sighting_id: number
  indicator_id: number
  type: string
  value: string
  display: string
  source_field: string
  span: [number, number] | null
  extractor: string
  role: IdRole
  role_source: 'model' | 'form' | 'officer' | 'none'
  status: string | null
  other_complaints: number
  review: Mark | null
}

const isIdentifier = (x: unknown): x is Identifier =>
  obj(x) && num(x.sighting_id) && num(x.indicator_id) && str(x.type) && str(x.value) && str(x.source_field) &&
  str(x.role) && str(x.role_source) && num(x.other_complaints) && (x.span === null || Array.isArray(x.span)) &&
  (x.review === null || (obj(x.review) && str(x.review.action)))
const isIdentifiers = (x: unknown): x is { identifiers: Identifier[] } =>
  obj(x) && Array.isArray(x.identifiers) && x.identifiers.every(isIdentifier)

export async function getIdentifiers(rev: number): Promise<Call<{ identifiers: Identifier[] }>> {
  return toCall(await request('GET', `/api/v1/revisions/${rev}/identifiers`), 200, isIdentifiers)
}

export async function markIdentifier(rev: number, body: { sighting_id: number; action: 'confirm' | 'reject' | 'role'; role?: IdRole; reason?: string }): Promise<Call<{ review_id: number }>> {
  return toCall(await request('POST', `/api/v1/revisions/${rev}/identifier-marks`, body), 201,
    (x): x is { review_id: number } => obj(x) && num(x.review_id))
}

export interface AddBody { type: string; value: string; role: IdRole; reason?: string; replaces?: number }
export async function addIdentifier(rev: number, body: AddBody): Promise<Call<{ sighting_id: number; batch_id: number }>> {
  return toCall(await request('POST', `/api/v1/revisions/${rev}/identifiers`, body), 201,
    (x): x is { sighting_id: number; batch_id: number } => obj(x) && num(x.sighting_id) && num(x.batch_id))
}

// ---------------------------------------------------------------- the model's reading (B11)

export interface Reading {
  id: number
  created_at: string
  abstained: boolean
  why_abstained: string | null
  summary: string | null
  points: { kind: string; words: string; span: [number, number] }[]
  fraud_types: { code: string; confidence: string; label: string; label_ta: string }[]
  checks: { points_dropped?: number; summary_dropped?: string[] | null; orders_removed?: number }
  model: string
  prompt_version: string
  synthetic: boolean
}
export interface ReadingAnswer { reading: Reading | null; requested: boolean; advice_only: true }

const isReading = (x: unknown): x is Reading =>
  obj(x) && num(x.id) && typeof x.abstained === 'boolean' && strOrNull(x.summary) && Array.isArray(x.points) &&
  Array.isArray(x.fraud_types) && obj(x.checks) && str(x.model)
const isReadingAnswer = (x: unknown): x is ReadingAnswer =>
  obj(x) && typeof x.requested === 'boolean' && x.advice_only === true && (x.reading === null || isReading(x.reading))

export async function getReading(rev: number): Promise<Call<ReadingAnswer>> {
  return toCall(await request('GET', `/api/v1/revisions/${rev}/reading`), 200, isReadingAnswer)
}

export async function askReading(rev: number): Promise<Call<{ requested: true; already_waiting: boolean }>> {
  return toCall(await request('POST', `/api/v1/revisions/${rev}/reading`), 202,
    (x): x is { requested: true; already_waiting: boolean } => obj(x) && x.requested === true)
}
