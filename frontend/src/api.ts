// Talks to the THADAM server. Anything that is not a well-formed answer counts as "not answering":
// it is never shown as Working.

export type PartStatus = 'ok' | 'down' | 'unknown'
export type NetworkMode = 'offline' | 'lab' | 'online'

export interface Part {
  name: string
  label: string
  required: boolean
  status: PartStatus
  detail: string
  reason_code: string
  params: Record<string, number>
}

export interface HealthBody {
  status: 'ok' | 'degraded'
  checked_at: string
  version: string
  network_mode: NetworkMode | null // as it counts now; null: the server could not read it
  network_setting: NetworkMode // the starting mode; the switch decides after its first press
  components: Part[]
}

export type HealthResult = { kind: 'answer'; body: HealthBody } | { kind: 'unreachable' }

const PART_STATUSES: readonly string[] = ['ok', 'down', 'unknown']
const NETWORK_MODES: readonly string[] = ['offline', 'lab', 'online']

function isHealthBody(x: unknown): x is HealthBody {
  if (!x || typeof x !== 'object') return false
  const b = x as Record<string, unknown>
  return (
    (b.status === 'ok' || b.status === 'degraded') &&
    typeof b.checked_at === 'string' &&
    (b.network_mode === null || NETWORK_MODES.includes(String(b.network_mode))) &&
    NETWORK_MODES.includes(String(b.network_setting)) &&
    Array.isArray(b.components) &&
    b.components.every(
      (c: Record<string, unknown>) =>
        typeof c?.name === 'string' && PART_STATUSES.includes(String(c?.status)) && typeof c?.reason_code === 'string',
    )
  )
}

export async function fetchHealth(): Promise<HealthResult> {
  try {
    const r = await fetch('/api/v1/health', { cache: 'no-store', headers: { Accept: 'application/json' } })
    // 200 = all required parts working, 503 = some not working. Both carry a full answer.
    if (r.status !== 200 && r.status !== 503) return { kind: 'unreachable' }
    const body: unknown = await r.json()
    return isHealthBody(body) ? { kind: 'answer', body } : { kind: 'unreachable' }
  } catch {
    return { kind: 'unreachable' }
  }
}

// ---------------------------------------------------------------- F02: sign in and accounts

export type Role = 'analyst' | 'reviewer' | 'admin' | 'auditor'
export const ROLES: readonly Role[] = ['analyst', 'reviewer', 'admin', 'auditor']

export interface Me {
  id: string
  username: string
  display_name: string
  role: Role
}

export interface UserRow extends Me {
  is_active: boolean
  totp_enrolled: boolean
  locked: boolean
  locked_until: string | null
  is_synthetic: boolean
  created_at: string
}

export type Answer = { status: number; body: unknown } | null // null: the server could not be reached

// Every request that changes something carries this header; the server refuses changes without it
// (a page on another site cannot add it). DECISIONS D20.
// All tabs of one browser share one sign-in. When the server answers 403 "forbidden" (this role may not do this), the
// account may have changed in another tab, so the app checks who is signed in now (App.tsx listens for this event).
export const ROLE_REFUSED_EVENT = 'thadam:role-refused'

export function noteRefusal(status: number, body: unknown) {
  if (status === 403 && obj(body) && body.detail === 'forbidden') window.dispatchEvent(new Event(ROLE_REFUSED_EVENT))
}

export async function request(method: 'GET' | 'POST' | 'PATCH', path: string, body?: unknown): Promise<Answer> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (method !== 'GET') {
    headers['X-Requested-With'] = 'thadam'
    headers['Content-Type'] = 'application/json'
  }
  try {
    const r = await fetch(path, {
      method,
      cache: 'no-store',
      credentials: 'same-origin',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    let parsed: unknown = null
    if (r.status !== 204) {
      try {
        parsed = await r.json()
      } catch {
        parsed = null
      }
    }
    noteRefusal(r.status, parsed)
    return { status: r.status, body: parsed }
  } catch {
    return null
  }
}

const detail = (a: Answer) => (a?.body && typeof a.body === 'object' ? (a.body as Record<string, unknown>).detail : undefined)

function isMe(x: unknown): x is Me {
  if (!x || typeof x !== 'object') return false
  const m = x as Record<string, unknown>
  return typeof m.id === 'string' && typeof m.username === 'string' && typeof m.display_name === 'string' &&
    ROLES.includes(m.role as Role)
}

function isUserRow(x: unknown): x is UserRow {
  if (!isMe(x)) return false
  const u = x as unknown as Record<string, unknown>
  return typeof u.is_active === 'boolean' && typeof u.totp_enrolled === 'boolean' && typeof u.locked === 'boolean'
}

export type MeResult = { kind: 'in'; me: Me } | { kind: 'out' } | { kind: 'unreachable' }

export async function getMe(): Promise<MeResult> {
  const a = await request('GET', '/api/v1/auth/me')
  if (a?.status === 200 && isMe(a.body)) return { kind: 'in', me: a.body }
  if (a?.status === 401) return { kind: 'out' }
  return { kind: 'unreachable' }
}

export type LoginResult =
  | { kind: 'totp' } | { kind: 'enrol'; uri: string } | { kind: 'wrong' } | { kind: 'locked' } | { kind: 'unreachable' }

export async function login(username: string, password: string): Promise<LoginResult> {
  const a = await request('POST', '/api/v1/auth/login', { username, password })
  if (a?.status === 200 && a.body && typeof a.body === 'object') {
    const b = a.body as Record<string, unknown>
    if (b.next === 'totp') return { kind: 'totp' }
    if (b.next === 'totp_enrol' && typeof b.otpauth_uri === 'string') return { kind: 'enrol', uri: b.otpauth_uri }
  }
  if (a?.status === 401) return { kind: 'wrong' }
  if (a?.status === 423) return { kind: 'locked' }
  return { kind: 'unreachable' }
}

export type CodeResult =
  | { kind: 'in'; me: Me } | { kind: 'wrong' } | { kind: 'restart' } | { kind: 'locked' } | { kind: 'unreachable' }

export async function sendCode(code: string): Promise<CodeResult> {
  const a = await request('POST', '/api/v1/auth/totp', { code })
  if (a?.status === 200 && isMe(a.body)) return { kind: 'in', me: a.body }
  if (a?.status === 401) return detail(a) === 'login_failed' ? { kind: 'wrong' } : { kind: 'restart' }
  if (a?.status === 423) return { kind: 'locked' }
  return { kind: 'unreachable' }
}

export async function logout(): Promise<void> {
  await request('POST', '/api/v1/auth/logout')
}

export type Call<T> =
  | { kind: 'ok'; value: T } | { kind: 'signed_out' } | { kind: 'error'; status: number; detail?: string } | { kind: 'unreachable' }

export function toCall<T>(a: Answer, ok: number, valid: (x: unknown) => x is T): Call<T> {
  if (a === null) return { kind: 'unreachable' }
  if (a.status === ok && valid(a.body)) return { kind: 'ok', value: a.body }
  if (a.status === 401) return { kind: 'signed_out' }
  const d = detail(a)
  return { kind: 'error', status: a.status, detail: typeof d === 'string' ? d : undefined }
}

const isUserList = (x: unknown): x is UserRow[] => Array.isArray(x) && x.every(isUserRow)
type Created = UserRow & { temporary_password: string }
const isCreated = (x: unknown): x is Created =>
  isUserRow(x) && typeof (x as unknown as Record<string, unknown>).temporary_password === 'string'

export async function listUsers(): Promise<Call<UserRow[]>> {
  return toCall(await request('GET', '/api/v1/users'), 200, isUserList)
}

export async function createUser(input: { display_name: string; username: string; role: Role }): Promise<Call<Created>> {
  return toCall(await request('POST', '/api/v1/users', input), 201, isCreated)
}

export type UserPatch = { display_name?: string; role?: Role; is_active?: boolean; unlock?: boolean }

export async function updateUser(id: string, patch: UserPatch): Promise<Call<UserRow>> {
  return toCall(await request('PATCH', `/api/v1/users/${encodeURIComponent(id)}`, patch), 200, isUserRow)
}

export async function resetTotp(id: string): Promise<Call<UserRow>> {
  return toCall(await request('POST', `/api/v1/users/${encodeURIComponent(id)}/reset-totp`), 200, isUserRow)
}

// ---------------------------------------------------------------- F05: daily NCRP intake

export type BatchState =
  | 'received' | 'mapping_required' | 'queued' | 'processing' | 'completed' | 'completed_with_errors' | 'failed'

export interface Batch {
  id: number
  file_name: string
  file_sha256: string
  file_size: number
  header_list: string[]
  mapping_profile_id: number | null
  state: BatchState
  row_count: number
  ok_count: number
  quarantined_count: number
  error_count: number
  uploaded_at: string
  completed_at: string | null
  is_synthetic: boolean
  uploaded_by: string
  last_error: string | null
  attempts: number | null
  pending_count: number | null // only while queued or processing
  layout_known?: boolean // waiting for mapping, but a layout for its columns has been saved since
}

export interface Limits {
  max_bytes: number
  max_rows: number
  real_data_allowed: boolean
}

export interface BatchRow {
  row_no: number
  state: 'pending' | 'quarantined' | 'done' | 'error'
  quarantine_reason: string | null
  error: string | null
  ack_no: string | null
  complainant_mobile_mask: string | null
  complaint_revision_id: number | null
}

export interface NcrpField {
  code: string
  label: string
  data_type: string
  is_pii: boolean
  is_placeholder: boolean
}

export interface Narrative {
  text: string | null
  redactions: Record<string, number>
  lang: string | null
  cleared_at: string | null
  warning: string
}

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x)

function isBatch(x: unknown): x is Batch {
  return obj(x) && typeof x.id === 'number' && typeof x.file_name === 'string' && typeof x.state === 'string' &&
    Array.isArray(x.header_list) && typeof x.row_count === 'number' && typeof x.uploaded_at === 'string'
}

const isBatchList = (x: unknown): x is { batches: Batch[]; limits: Limits } =>
  obj(x) && Array.isArray(x.batches) && x.batches.every(isBatch) && obj(x.limits) &&
  typeof x.limits.max_bytes === 'number' && typeof x.limits.max_rows === 'number' &&
  typeof x.limits.real_data_allowed === 'boolean'

const isRows = (x: unknown): x is { rows: BatchRow[] } =>
  obj(x) && Array.isArray(x.rows) && x.rows.every((r) => obj(r) && typeof r.row_no === 'number' && typeof r.state === 'string')

const isFields = (x: unknown): x is { notice: string; fields: NcrpField[] } =>
  obj(x) && typeof x.notice === 'string' && Array.isArray(x.fields) &&
  x.fields.every((f) => obj(f) && typeof f.code === 'string' && typeof f.is_pii === 'boolean')

const isNarrative = (x: unknown): x is Narrative =>
  obj(x) && (x.text === null || typeof x.text === 'string') && obj(x.redactions) && typeof x.warning === 'string'

const isUploaded = (x: unknown): x is { batch: Batch; duplicate: boolean } =>
  obj(x) && isBatch(x.batch) && typeof x.duplicate === 'boolean'

export async function listBatches(): Promise<Call<{ batches: Batch[]; limits: Limits }>> {
  return toCall(await request('GET', '/api/v1/batches'), 200, isBatchList)
}

export async function getBatch(id: number): Promise<Call<Batch>> {
  return toCall(await request('GET', `/api/v1/batches/${id}`), 200, isBatch)
}

export async function listRows(id: number, state: BatchRow['state'] | null, offset: number): Promise<Call<{ rows: BatchRow[] }>> {
  const q = `${state ? `state=${state}&` : ''}offset=${offset}&limit=${ROWS_PER_PAGE}`
  return toCall(await request('GET', `/api/v1/batches/${id}/rows?${q}`), 200, isRows)
}
export const ROWS_PER_PAGE = 100

export async function ncrpFields(): Promise<Call<{ notice: string; fields: NcrpField[] }>> {
  return toCall(await request('GET', '/api/v1/ncrp-fields'), 200, isFields)
}

export async function saveMapping(id: number, name: string, columns: Record<string, string | null>): Promise<Call<unknown>> {
  return toCall(await request('POST', `/api/v1/batches/${id}/mapping`, { name, columns }), 200, obj)
}

export async function readNarrative(revisionId: number): Promise<Call<Narrative>> {
  return toCall(await request('GET', `/api/v1/revisions/${revisionId}/narrative`), 200, isNarrative)
}

/** 201 new file, 200 same file again, 202 needs column matching. The file goes as the raw body (no form encoding);
 * its name is percent-encoded because a request header cannot carry Tamil letters. */
export type Upload =
  | { kind: 'queued' | 'duplicate' | 'mapping'; batch: Batch } | { kind: 'refused'; code: string }
  | { kind: 'signed_out' } | { kind: 'unreachable' }

export async function uploadBatch(file: File): Promise<Upload> {
  let r: Response
  try {
    r = await fetch('/api/v1/batches', {
      method: 'POST',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/octet-stream',
        'X-Requested-With': 'thadam',
        'X-File-Name': encodeURIComponent(file.name),
      },
      body: file,
    })
  } catch {
    return { kind: 'unreachable' }
  }
  let body: unknown = null
  try {
    body = await r.json()
  } catch {
    body = null
  }
  if (r.status === 401) return { kind: 'signed_out' }
  noteRefusal(r.status, body)
  if ([200, 201, 202].includes(r.status) && isUploaded(body)) {
    const kind = r.status === 201 ? 'queued' : r.status === 202 ? 'mapping' : 'duplicate'
    return { kind, batch: body.batch }
  }
  if (r.status === 413) return { kind: 'refused', code: 'file_too_large' }
  if ((r.status === 422 || r.status === 403) && obj(body) && typeof body.detail === 'string') return { kind: 'refused', code: body.detail }
  return { kind: 'refused', code: `http_${r.status}` }
}

// ---------------------------------------------------------------- C54: the Online / Offline switch
type Switched = { network_mode: NetworkMode }
const isSwitched = (x: unknown): x is Switched =>
  !!x && typeof x === 'object' && NETWORK_MODES.includes(String((x as Record<string, unknown>).network_mode))

export async function switchNetwork(mode: NetworkMode): Promise<Call<Switched>> {
  return toCall(await request('POST', '/api/v1/network-mode', { mode }), 200, isSwitched)
}
