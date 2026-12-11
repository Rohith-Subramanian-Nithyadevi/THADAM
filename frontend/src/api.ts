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
