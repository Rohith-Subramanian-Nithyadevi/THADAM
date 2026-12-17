// F22: calls and shapes for campaigns.
import { request, toCall, type Call } from './api'

export type Campaign = { id: number; code: string; status: 'open' | 'actioned' | 'closed'; websites: number; complaints: number; reported_amount: number; names: string[]; leads: number }
export type LinkProof = { source: string; value: string; capture_id?: number; revision_id?: number; snapshot_id?: number }
export type LinkEnd = { id: number; name: string; member: boolean; proof: LinkProof }
export type CampaignLink = { a: LinkEnd; b: LinkEnd; type: string; strength: 'strong' | 'weak'; label_en: string; label_ta: string }
/** F24: a website that joined after the campaign was actioned or closed. A lead, not proof. */
export type Lead = { id: number; website: string; campaign_status: 'actioned' | 'closed'; actioned_at: string; detected_at: string; gap_days: number; reasons: { type: string; label_en: string; value: string | null }[] }
export type CampaignDetail = Campaign & {
  members: { id: number; name: string }[]
  leads: Lead[]
  links: CampaignLink[]
  history: { kind: string; by: string | null; detail: { reason?: string }; at: string }[]
}

const has = (x: unknown, key: string): x is Record<string, unknown> => !!x && typeof x === 'object' && Array.isArray((x as Record<string, unknown>)[key])
const isList = (x: unknown): x is { campaigns: Campaign[] } => has(x, 'campaigns')
const isDetail = (x: unknown): x is CampaignDetail => has(x, 'members') && has(x, 'links') && has(x, 'history')

export async function listCampaigns(): Promise<Call<{ campaigns: Campaign[] }>> {
  return toCall(await request('GET', '/api/v1/campaigns'), 200, isList)
}
export async function getCampaign(id: number): Promise<Call<CampaignDetail>> {
  return toCall(await request('GET', `/api/v1/campaigns/${id}`), 200, isDetail)
}
/** path is "<id>/split", "<id>/status" or "merge". */
export async function changeCampaign(path: string, body: Record<string, unknown>): Promise<Call<unknown>> {
  const a = await request('POST', `/api/v1/campaigns/${path}`, body)
  return toCall(a, path === 'merge' ? 200 : 204, (x): x is unknown => x !== undefined)
}
