// F28: calls and shapes for the AI investigator (read-only steps, at most 12; its notes are advice).
import { request, toCall, type Call } from './api'
import { shown } from './monitoring'

export type Step = { n: number; kind: 'tool' | 'finish' | 'refused' | 'unusable'; tool: string | null; argument: string | null; reason: string | null; result: unknown; at: string }
export type Investigation = { id: number; website: string; requested_by: string; requested_at: string; status: 'queued' | 'running' | 'done' | 'stopped_budget' | 'failed'; model: string | null; prompt_version: string | null; finished_at: string | null; notes: string | null; stop_reason: string | null; max_steps: number; steps: Step[] }

const list = (x: unknown): x is { investigations: Investigation[] } => !!x && typeof x === 'object' && Array.isArray((x as { investigations?: unknown }).investigations)
export const listInvestigations = async (site: number): Promise<Call<{ investigations: Investigation[] }>> =>
  toCall(await request('GET', `/api/v1/websites/${site}/investigations`), 200, list)
export const askInvestigator = async (site: number) =>
  toCall(await request('POST', `/api/v1/websites/${site}/investigations`), 201, (x: unknown): x is { id: number } => !!x && typeof x === 'object')

/** A tool result in plain words for the trace table. */
export const resultText = (r: unknown, none: string) => (r === null || r === undefined ? '' : shown(r, none)).slice(0, 600)
