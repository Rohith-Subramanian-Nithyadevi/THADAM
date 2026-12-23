// F15: calls behind the Triage queue and the Case view. Same rules as api.ts: anything that is not a well-formed
// answer counts as an error, never as a result.
import { noteRefusal, request, toCall, type Call } from './api'

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)
const has = <T>(...keys: string[]) => (x: unknown): x is T => obj(x) && keys.every((k) => k in x)

export type Level = 'low' | 'medium' | 'high' | 'critical'
export type Step = 'to_decide' | 'to_approve' | 'done'
export type ReviewState =
  | 'ai_proposed' | 'under_review' | 'confirmed' | 'rejected' | 'modified' | 'needs_examination' | 'benign_false_positive'

export interface WebsiteType { code: string; label_ps: string; label_ta: string; official?: boolean }

export interface ScoreNumbers {
  level: Level | null
  red_flag_pct: string | null
  pct_label: string
  coverage_pct: string | null
  red_flags: number
  evaluated_criteria: number
  applicable_criteria: number
}

export interface QueueRow {
  id: number
  ncrp_ack_no: string
  website: { id: number; type: string; value: string }
  batch_id: number
  created_at: string
  step: Step
  returned: boolean
  state: ReviewState
  website_type: WebsiteType | null
  score: ScoreNumbers | null
  status: string
}

/** The lists of records (Stage 6). "returned" and "further" are parts of "to_decide" that the server lists on their own. */
export type QueueStep = Step | 'all' | 'returned' | 'further'
export const QUEUE_STEPS: readonly QueueStep[] = ['to_decide', 'to_approve', 'returned', 'further', 'done', 'all']

export interface Queue {
  /** "returned" and "further" come from servers updated in Stage 6; an older answer leaves them out. */
  counts: Record<Step | 'all', number> & Partial<Record<'returned' | 'further', number>>
  records: QueueRow[]
  offset: number
  limit: number
}

export interface ExportFilter {
  step: QueueStep
  level: Level | 'not_scored' | ''
  find: string
  /** The daily file (batch) number; empty for every file. */
  batch?: string
}
/** The server gives out at most this many records in one file (app/output.py). */
export const EXPORT_LIMIT = 2000

const isQueue = (x: unknown): x is Queue =>
  has('counts', 'records')(x) && Array.isArray((x as Queue).records) && obj((x as Queue).counts)

/** How many records each list holds with these filters (one row is read with them). */
export async function getRecordCounts(f: ExportFilter): Promise<Call<Queue>> {
  const q = new URLSearchParams({ step: f.step, sort: 'newest', offset: '0', limit: '1' })
  if (f.level) q.set('level', f.level)
  if (f.find.trim()) q.set('find', f.find.trim())
  if (f.batch && /^\d+$/.test(f.batch)) q.set('batch_id', f.batch)
  return toCall(await request('GET', `/api/v1/records?${q}`), 200, isQueue)
}

export interface Decision {
  id: number
  action: string
  state: ReviewState
  website_type: string | null
  fraud_type: string | null
  remarks: string | null
  evidence: string[]
  by: string
  by_role: string
  at: string
}

export interface CaseRecord {
  id: number
  complaint: { id: number; ncrp_ack_no: string; revision_id: number; synthetic: boolean }
  website: { id: number; type: string; value: string }
  other_websites: { id: number; value: string }[]
  state: ReviewState
  website_type: WebsiteType | null
  fraud_type: { code: string; label: string; label_ta: string } | null
  approval: { state: 'none' | 'pending' | 'approved' | 'returned'; by?: string; at?: string; remark?: string | null }
  proposal: { id: number; website_type_top3: { code: string; confidence: string }[]; confidence: string | null; abstained: boolean } | null
  decisions: Decision[]
  approvals: { id: number; decision: string; decision_id: number; remark: string | null; by: string; at: string }[]
}

export interface Flag {
  id: number
  rule_code: string
  title_en: string
  title_ta: string
  ps_reference: string | null
  family: string
  weight: number
  applicable: boolean
  result: boolean | null
  reason_en: string
  reason_ta: string
  evidence: unknown
  human: { state: 'confirmed' | 'rejected'; by: string; at: string; remark: string | null; current: boolean } | null
}

export interface Score extends ScoreNumbers {
  run_id: number
  computed_at: string
  hard_rule_code: string | null
  config: { version: number; sha256: string; active: boolean }
  flags: Flag[]
}

export interface Correlation {
  status: { primary: string; secondary: string[]; facts: { status: string; source: string; reason: string | null; since: string }[] }
  reports: { complaints: number; batches: number; first: string | null; last: string | null }
  lookalikes: { domain: string; method: string; score: number; brand: string | null; direction: string }[]
  indicator?: { id: number; type: string; value: string }
  domain?: { registrable: string } | null
}

export interface CaptureRow { job_id: number; capture_id: number | null; state: string; outcome: string | null; finished_at: string | null; requested_at: string }
export interface Capture {
  capture_id: number
  input_url: string
  final_url: string | null
  outcome: string
  detail: string | null
  http_status: number | null
  finished_at: string
  page_title: string | null
  screenshot_sha256: string | null
  hops: { no: number; url: string; status: number | null; location: string | null; ip: string | null }[]
  files: { kind: string; sha256: string; size: number; mime: string }[]
  blocked_requests: { method: string; url: string; reason: string }[]
}

export interface IntelField { field: string; state: 'available' | 'none' | 'unknown'; value?: unknown; source?: string | null; reason?: string | null; disagreement?: unknown }
export interface Intel { domain: string; fields: IntelField[] }

export type BlacklistState = 'confirmed_blacklisted' | 'reported' | 'suspected' | 'not_found' | 'unknown'
export interface Blacklist {
  state: BlacklistState
  state_label: string
  reason: { en: string; ta: string }
  items: {
    blacklisted_domain: string | null
    source: string | null
    blacklist_time: { listed_at: string | null; copy_refreshed_at: string | null } | null
    category: string | null
    reliability: number | string | null
    previous_complaints: number
    previous_actions: number
    related_blacklisted: { domain: string; link: string; why: string }[]
  }
  sources: { source: string; name: string; current: boolean; refreshed_at: string | null; listed: boolean }[]
}

export interface ListSource {
  code: string
  name: string
  kind: 'lab_feed' | 'file_list'
  reliability: number | string
  ttl_hours: number
  licence_note: string
  authorised: boolean
  enabled: boolean
  lab_only: boolean
  is_placeholder: boolean
  entries: number
  in_use: boolean
  current: boolean
  refreshed_at: string | null
  last_status: string | null
  last_detail: string | null
}

// F18: the 11 PS (h) parameters; `value` holds the exact PS words (or Unknown).
export interface PayParameter { code: string; name: string; value: string; detail: string[] }
export interface PayFinding {
  mode: string; mode_label: { en: string; ta: string }; extractor: string; value: string | null; beneficiary: string | null
  gateway_domain: string | null; gateway_name: string | null; evidence_sha256: string; quote: string | null
  confidence: string | null; is_picture: boolean
}
export interface PayLink { url: string; outcome: string | null; landed_host: string | null; gateway: string | null; landed_suspicious: string[] }
export interface Payment {
  analysed: boolean; at: string | null; problems: string | null; parameters: PayParameter[]; flags: Flag[]
  findings: PayFinding[]; links: PayLink[]
}
// F19: the 37 PS (i) parameters in their four families, answered from the score.
export type ParameterState = 'found' | 'not_found' | 'unknown' | 'not_applicable'
export interface RiskProfile {
  scored: boolean
  counts: Record<ParameterState, number>
  families: { family: string; name: string; name_ta: string
    parameters: { name: string; name_ta: string; state: ParameterState; rules: string[]; reasons: { en: string; ta: string }[] }[] }[]
}
// F21: the consolidated record of PS section C, 24 fields with the PS names.
export interface OutputRecord {
  fields: { name: string; value: string }[]
  action: { value: string; rule: number; reason: string; reason_ta?: string }
  synthetic: boolean
}
// F20: what the local model suggested. Advice only: a person decides.
export interface AiPick { code: string; confidence: string; label: string; label_ta: string }
export interface Suggestion {
  id: number; created_at: string; website_types: AiPick[]; fraud_types: AiPick[]; confidence: string; abstained: boolean
  why_abstained: string | null; reasons: { signal: string; source: 'complaint' | 'page' | 'fact'; words: string }[]
  signals: { code: string; name: string; state: 'given' | 'not_available'; why: string | null; facts: string[]; used: boolean }[]
  reasons_dropped: number; orders_removed: number; model: string; prompt_version: string; page_read: boolean
}
export interface IndicatorRow { indicator_id: number; type: string; value: string; source_field: string; role: string; role_source: string }

export interface Bundle { id: number; manifest_sha256: string; created_by: string; created_at: string; has_wacz: boolean }
/** Stage 6 (B13): one row of the list of every sealed bundle. */
export interface BundleRow extends Bundle {
  record_id: number
  ncrp_ack_no: string
  website: string
  synthetic: boolean
  notice: { id: number; ref_no: string } | null
}
export interface BundleList { total: number; offset: number; limit: number; bundles: BundleRow[] }
export const BUNDLES_PAGE = 50
/** A file an officer attached to a decision: stored once, named by its SHA-256. */
export interface EvidenceFile { sha256: string; mime: string; size: number; name: string }
export interface PsItem { no: number; name: string; status: 'available' | 'not available'; value: unknown; files: string[]; reason?: string }
export interface Checked { valid: boolean; files_checked: number; problems: { file: string; problem: string }[] }

export interface NoticeRow { id: number; ref_no: string; created_at: string; created_by: string; state: string }
export interface Prepared {
  template: { code: string; version?: number; subject_en: string; subject_ta: string }
  /** The category the two officers decided (the server sends it; older answers may not). */
  category?: { code: string; label_ps: string; label_ta: string }
  suggested_addressees: { role: string; name: string; email: string }[]
  configured_provisions: string | null
  label: string
}
export interface NoticeInput {
  record_ids: number[]
  addressee_name: string
  addressee_email: string
  officer_name: string
  officer_rank: string
  authorisation_order_no: string
  authorisation_order_date: string | null
  provisions: string
}

export interface FraudTypes {
  note: string
  categories: { code: string; label: string; label_ta: string }[]
  fraud_types: { code: string; category: string | null; label: string; label_ta: string }[]
}

const get = async <T>(path: string, ok: (x: unknown) => x is T) => toCall(await request('GET', path), 200, ok)
const post = async <T>(path: string, body: unknown, ok: (x: unknown) => x is T, code = 201) =>
  toCall(await request('POST', path, body), code, ok)

export const getRecord = (id: number) => get(`/api/v1/records/${id}`, has<{ record: CaseRecord }>('record'))
export const getScore = (site: number) => get(`/api/v1/websites/${site}/score`, has<{ score: Score | null }>('score'))
export const getCorrelation = (site: number) =>
  get(`/api/v1/indicators/${site}/correlation`, has<Correlation>('status', 'reports', 'lookalikes'))
export const getCaptures = (site: number) =>
  get(`/api/v1/websites/${site}/captures`, has<{ captures: CaptureRow[] }>('captures'))
export const getCapture = (id: number) => get(`/api/v1/captures/${id}`, has<Capture>('capture_id', 'hops', 'files'))
export const getIntel = (site: number) => get(`/api/v1/domains/${site}/intel`, has<Intel>('domain', 'fields'))
export const getPayment = (site: number) =>
  get(`/api/v1/websites/${site}/payment`, has<Payment>('parameters', 'flags', 'findings', 'links'))
export const getRiskProfile = (site: number) =>
  get(`/api/v1/websites/${site}/risk-profile`, has<RiskProfile>('families', 'counts'))
export const getOutput = (record: number) =>
  get(`/api/v1/records/${record}/output`, has<OutputRecord>('fields', 'action'))
/** The address of the PS section C export of the list as it is filtered now. */
export function exportUrl(kind: 'csv' | 'xlsx', f: ExportFilter): string {
  const q = new URLSearchParams({ step: f.step })
  if (f.level) q.set('level', f.level)
  if (f.find.trim()) q.set('find', f.find.trim())
  if (f.batch && /^\d+$/.test(f.batch)) q.set('batch_id', f.batch)
  return `/api/v1/output-records.${kind}?${q}`
}
export const getSuggestion = (record: number) =>
  get(`/api/v1/records/${record}/suggestion`, has<{ suggestion: Suggestion | null; requested: boolean }>('suggestion', 'requested'))
export const askSuggestion = async (record: number): Promise<Call<{ queued: boolean }>> =>
  toCall(await request('POST', `/api/v1/records/${record}/suggestion`), 202, has<{ queued: boolean }>('queued'))
export const getBlacklist = (site: number) =>
  get(`/api/v1/domains/${site}/blacklist`, has<Blacklist>('state', 'reason', 'items', 'sources'))
export const getListSources = () => get('/api/v1/intel-sources', has<{ sources: ListSource[] }>('sources'))
export const switchSource = (code: string, enabled: boolean) =>
  post(`/api/v1/intel-sources/${code}/enabled`, { enabled }, has<object>('code', 'enabled'), 200)

/** The file itself is the body. A refused list comes back with the reason in words, e.g. "list has no 'value' column". */
export async function loadList(code: string, file: File): Promise<Call<{ entries: number; bad_rows: number }>> {
  try {
    const r = await fetch(`/api/v1/intel-sources/${code}/list`, {
      method: 'POST',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: { Accept: 'application/json', 'Content-Type': 'application/octet-stream', 'X-Requested-With': 'thadam' },
      body: file,
    })
    const body: unknown = await r.json().catch(() => null)
    noteRefusal(r.status, body)
    if (r.status === 422 && obj(body) && obj(body.detail)) return { kind: 'error', status: 422, detail: String(body.detail.reason) }
    return toCall({ status: r.status, body }, 201, has<{ entries: number; bad_rows: number }>('entries', 'bad_rows'))
  } catch {
    return { kind: 'unreachable' }
  }
}
/** Stage 6: every sealed bundle, newest first (B13). */
export async function getAllBundles(f: { find?: string; offset?: number }): Promise<Call<BundleList>> {
  const q = new URLSearchParams({ offset: String(f.offset ?? 0), limit: String(BUNDLES_PAGE) })
  if (f.find?.trim()) q.set('find', f.find.trim())
  const ok = (x: unknown): x is BundleList => has<BundleList>('total', 'bundles')(x) && Array.isArray((x as BundleList).bundles) &&
    (x as BundleList).bundles.every((b) => obj(b) && typeof b.id === 'number' && typeof b.record_id === 'number' && typeof b.manifest_sha256 === 'string')
  return toCall(await request('GET', `/api/v1/evidence-bundles?${q}`), 200, ok)
}

/** F12: a PNG, JPEG or PDF an officer attaches to a decision. The server reads the type from the bytes and keeps the
 * file once; the decision then names it by its SHA-256. */
export async function uploadEvidence(file: File): Promise<Call<EvidenceFile>> {
  try {
    const r = await fetch('/api/v1/evidence-files', {
      method: 'POST',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json', 'Content-Type': 'application/octet-stream', 'X-Requested-With': 'thadam',
        'X-File-Name': encodeURIComponent(file.name.slice(0, 200) || 'evidence'),
      },
      body: file,
    })
    const body: unknown = await r.json().catch(() => null)
    const ok = (x: unknown): x is EvidenceFile => obj(x) && typeof x.sha256 === 'string' && /^[0-9a-f]{64}$/.test(x.sha256) &&
      typeof x.mime === 'string' && typeof x.size === 'number'
    const call = toCall({ status: r.status, body }, 201, ok)
    return call.kind === 'ok' ? { kind: 'ok', value: { ...call.value, name: file.name } } : call
  } catch {
    return { kind: 'unreachable' }
  }
}

/** F25: a bundle ZIP from anywhere is checked on the server and thrown away, never stored. */
export async function verifyFile(file: File): Promise<Call<Checked & { bundle_id: number | null; manifest_sha256: string | null }>> {
  try {
    const r = await fetch('/api/v1/evidence-bundles/verify-file', {
      method: 'POST',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: { Accept: 'application/json', 'Content-Type': 'application/octet-stream', 'X-Requested-With': 'thadam' },
      body: file,
    })
    const body: unknown = await r.json().catch(() => null)
    noteRefusal(r.status, body)
    return toCall({ status: r.status, body }, 200, has<Checked & { bundle_id: number | null; manifest_sha256: string | null }>('valid', 'files_checked', 'problems'))
  } catch {
    return { kind: 'unreachable' }
  }
}
export const getIndicators = (rev: number) =>
  get(`/api/v1/revisions/${rev}/indicators`, has<{ indicators: IndicatorRow[]; extracted: boolean }>('indicators'))
export const getWebsiteTypes = () => get('/api/v1/website-types', has<{ website_types: WebsiteType[] }>('website_types'))
export const getFraudTypes = () => get('/api/v1/fraud-types', has<FraudTypes>('fraud_types', 'categories'))
export const getBundles = (rec: number) =>
  get(`/api/v1/records/${rec}/evidence-bundles`, has<{ bundles: Bundle[] }>('bundles'))
export const getBundle = (id: number) =>
  get(`/api/v1/evidence-bundles/${id}`, has<{ bundle: Bundle; manifest: { ps_items: PsItem[] } }>('bundle', 'manifest'))
export const getNotices = (rec: number) =>
  get(`/api/v1/notices?record_id=${rec}`, has<{ notices: NoticeRow[] }>('notices'))
export const prepareNotice = (rec: number) =>
  get(`/api/v1/notices/prepare?record_id=${rec}`, has<Prepared>('template', 'suggested_addressees'))

export const decide = (rec: number, body: Record<string, unknown>) =>
  post(`/api/v1/records/${rec}/decisions`, body, has<{ state: ReviewState }>('decision_id', 'state'))
export const approveRecord = (rec: number, decision: 'approved' | 'returned', remark?: string) =>
  post(`/api/v1/records/${rec}/approval`, { decision, ...(remark ? { remark } : {}) }, has<object>('approval_id'))
export const confirmFlag = (flag: number, state: 'confirmed' | 'rejected', remark?: string) =>
  post(`/api/v1/flags/${flag}/confirmation`, { state, ...(remark ? { remark } : {}) }, has<object>('confirmation_id'))
export const makeBundle = (rec: number) =>
  post(`/api/v1/records/${rec}/evidence-bundles`, undefined, has<{ bundle: Bundle; manifest: { ps_items: PsItem[] } }>('bundle'))
export const verifyBundle = (id: number) =>
  post(`/api/v1/evidence-bundles/${id}/verify`, undefined, has<Checked>('valid', 'files_checked', 'problems'), 200)
export const draftNotice = (body: NoticeInput) => post('/api/v1/notices', body, has<NoticeRow>('id', 'ref_no', 'state'))
export const approveNotice = (id: number, decision: 'approved' | 'returned', remark?: string) =>
  post(`/api/v1/notices/${id}/approval`, { decision, ...(remark ? { remark } : {}) }, has<object>('approval_id'))

/** Ask for new work: 201 = queued now, 200 = one is already waiting or was made in the last hour. */
async function ask(path: string): Promise<Call<{ fresh: boolean }>> {
  const a = await request('POST', path)
  if (a && (a.status === 200 || a.status === 201) && obj(a.body)) return { kind: 'ok', value: { fresh: a.status === 201 } }
  return toCall<{ fresh: boolean }>(a, -1, (_x): _x is { fresh: boolean } => false)
}
export const askCapture = (site: number) => ask(`/api/v1/websites/${site}/captures`)
export const askIntel = (site: number) => ask(`/api/v1/domains/${site}/intel`)
export const askScore = (site: number) => ask(`/api/v1/websites/${site}/score`)
