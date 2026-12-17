// F27: rule configurations, the back-test of a draft and its activation by a checker.
import { request, toCall, type Call } from './api'

export type ConfigRow = { id: number; version: number; state: 'draft' | 'active' | 'retired'; sha256: string; note: string; authored_by: string | null; activated_by: string | null; activated_at: string | null; created_at: string }
export type Rule = { code: string; family: string; title_en: string; title_ta: string; weight: number; detector: string; [k: string]: unknown }
export type Config = { schema: string; note?: string; levels: { level: string; min_pct: number | string }[]; params: Record<string, number>; rules: Rule[]; hard_rules: { code: string; rule: string; min_level: string; description: string }[] }
export type SiteMove = { website_id: number; website: string; now: { rank: number; pct: string | number | null; level: string | null }; draft: { rank: number; pct: string | number | null; level: string | null }; rank_change: number; level_changed: boolean }
export type BackTest = { draft: { id: number; version: number }; active: { id: number; version: number }; websites: number; moved_up: number; moved_down: number; level_changed: number; unreadable: string[]; unreachable: string[]; sites: SiteMove[]; note: string }

const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object'
const has = <T,>(...keys: string[]) => (x: unknown): x is T => obj(x) && keys.every((k) => k in x)

export const listConfigs = async () => toCall(await request('GET', '/api/v1/rule-configs'), 200, has<{ configs: ConfigRow[] }>('configs'))
export const readConfig = async (id: number) => toCall(await request('GET', `/api/v1/rule-configs/${id}`), 200, has<ConfigRow & { config: Config }>('config'))
export const backTest = async (id: number) => toCall(await request('GET', `/api/v1/rule-configs/${id}/back-test`), 200, has<BackTest>('sites', 'unreachable'))
export async function saveDraft(config: Config, note: string): Promise<Call<{ id: number; version: number }> | { kind: 'invalid'; errors: string[] }> {
  const a = await request('POST', '/api/v1/rule-configs', { config, note })
  if (a && a.status === 422 && obj(a.body) && obj(a.body.detail) && Array.isArray(a.body.detail.errors)) return { kind: 'invalid', errors: a.body.detail.errors.map(String) }
  return toCall(a, 201, has<{ id: number; version: number }>('id', 'version'))
}
/** 409 with reasons = an action of Action Recommended could never be given with this draft. */
export async function activate(id: number): Promise<Call<{ rescore_queued: number }> | { kind: 'unreachable_action'; reasons: string[] }> {
  const a = await request('POST', `/api/v1/rule-configs/${id}/activate`)
  if (a && a.status === 409 && obj(a.body) && obj(a.body.detail) && Array.isArray(a.body.detail.reasons)) return { kind: 'unreachable_action', reasons: a.body.detail.reasons.map(String) }
  return toCall(a, 200, has<{ rescore_queued: number }>('rescore_queued'))
}
