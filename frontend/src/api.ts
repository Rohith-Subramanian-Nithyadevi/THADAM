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
  network_mode: NetworkMode
  components: Part[]
}

export type HealthResult = { kind: 'answer'; body: HealthBody } | { kind: 'unreachable' }

const PART_STATUSES: readonly string[] = ['ok', 'down', 'unknown']

function isHealthBody(x: unknown): x is HealthBody {
  if (!x || typeof x !== 'object') return false
  const b = x as Record<string, unknown>
  return (
    (b.status === 'ok' || b.status === 'degraded') &&
    typeof b.checked_at === 'string' &&
    ['offline', 'lab', 'online'].includes(String(b.network_mode)) &&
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

type Answer = { status: number; body: unknown } | null // null: the server could not be reached

// Every request that changes something carries this header; the server refuses changes without it
// (a page on another site cannot add it). DECISIONS D20.
async function request(method: 'GET' | 'POST' | 'PATCH', path: string, body?: unknown): Promise<Answer> {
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

function toCall<T>(a: Answer, ok: number, valid: (x: unknown) => x is T): Call<T> {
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
