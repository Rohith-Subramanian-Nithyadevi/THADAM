// F23: calls and shapes for monitoring and alerts.
import { request, toCall, type Call } from './api'

export type Tier = 'hourly' | 'daily' | 'weekly'
export type Target = { id: number; website_id: number; website: string; tier: Tier; active: boolean; next_due_at: string; last_run_at: string | null; checking: boolean; open_alerts: number }
export type Alert = { id: number; website: string; website_id: number; type: string; name_en: string; name_ta: string; severity: 'low' | 'medium' | 'high'; before: unknown; after: unknown; detected_at: string; state: 'open' | 'acknowledged'; acknowledged_by: string | null; acknowledged_at: string | null; note: string | null }

const has = <T,>(key: string) => (x: unknown): x is T => !!x && typeof x === 'object' && Array.isArray((x as Record<string, unknown>)[key])
const any = (x: unknown): x is unknown => x !== undefined

export async function listTargets(website?: number): Promise<Call<{ targets: Target[] }>> {
  return toCall(await request('GET', `/api/v1/monitor/targets${website ? `?website_id=${website}` : ''}`), 200, has<{ targets: Target[] }>('targets'))
}
export async function listAlerts(state: '' | 'open' | 'acknowledged'): Promise<Call<{ alerts: Alert[] }>> {
  return toCall(await request('GET', `/api/v1/alerts${state ? `?state=${state}` : ''}`), 200, has<{ alerts: Alert[] }>('alerts'))
}
export const watch = async (website_id: number, tier: Tier) => toCall(await request('POST', '/api/v1/monitor/targets', { website_id, tier }), 201, any)
export const changeTarget = async (id: number, body: { tier?: Tier; active?: boolean }) => toCall(await request('PATCH', `/api/v1/monitor/targets/${id}`, body), 204, any)
export const checkNow = async (id: number) => toCall(await request('POST', `/api/v1/monitor/targets/${id}/check`), 202, any)
export const acknowledge = async (id: number, note: string) => toCall(await request('POST', `/api/v1/alerts/${id}/acknowledge`, note.trim() ? { note: note.trim() } : {}), 204, any)
export const alertsUrl = (kind: 'csv' | 'xlsx', state: '' | 'open' | 'acknowledged') => `/api/v1/alerts.${kind}${state ? `?state=${state}` : ''}`

/** A value as it was read, in plain words; an empty list reads "none found". */
export function shown(v: unknown, none: string): string {
  if (Array.isArray(v)) return v.length ? v.map((x) => (x && typeof x === 'object' ? `(${shown(x, none)})` : String(x))).join(', ') : none
  if (v && typeof v === 'object') return Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k}: ${shown(x, none)}`).join('; ')
  return String(v)
}

/** Two lists read as what went and what came, so an officer does not compare them by eye. Null when they are not lists. */
export function listChange(before: unknown, after: unknown): { gone: unknown[]; came: unknown[]; same: number } | null {
  if (!Array.isArray(before) || !Array.isArray(after)) return null
  const key = (x: unknown) => JSON.stringify(x)
  const was = new Set(before.map(key))
  const is = new Set(after.map(key))
  const gone = before.filter((x) => !is.has(key(x)))
  return { gone, came: after.filter((x) => !was.has(key(x))), same: before.length - gone.length }
}
