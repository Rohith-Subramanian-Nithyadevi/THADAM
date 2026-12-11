// Health answers shaped exactly like GET /api/v1/health returns them (test fixtures only).
import type { HealthBody } from '../api'

const part = (
  name: string,
  status: 'ok' | 'down' | 'unknown',
  reason_code: string,
  params: Record<string, number> = {},
  detail = 'technical detail',
  required = true,
) => ({ name, label: name, required, status, detail, reason_code, params })

export const HEALTHY: HealthBody = {
  status: 'ok',
  checked_at: '2026-12-12T08:35:31+00:00',
  version: '0.1.0',
  network_mode: 'offline',
  components: [
    part('database', 'ok', 'db_ok', {}, 'PostgreSQL 16.16 (Debian 16.16-1.pgdg12+1)'),
    part('job_queue', 'ok', 'queue_ok', {}, 'Redis 8.2.13'),
    part('worker', 'ok', 'worker_ok', { count: 1 }, '1 worker(s) answered'),
    part('scheduler', 'ok', 'scheduler_ok', { seconds: 12 }, 'Last heartbeat 12 s ago'),
    part('language_model', 'down', 'llm_down', {}, 'No model runtime answered at http://host.docker.internal:11434/v1', false),
    part('file_storage', 'ok', 'storage_ok', {}, 'Writable; 953.6 GB free'),
  ],
}

export const QUEUE_DOWN: HealthBody = {
  ...HEALTHY,
  status: 'degraded',
  components: [
    part('database', 'ok', 'db_ok'),
    part('job_queue', 'down', 'queue_unreachable', {}, 'Error -2 connecting to redis:6379'),
    part('worker', 'unknown', 'queue_down'),
    part('scheduler', 'unknown', 'queue_down'),
    part('language_model', 'unknown', 'queue_down', {}, '', false),
    part('file_storage', 'ok', 'storage_ok'),
  ],
}

export const LAB_MODE: HealthBody = { ...HEALTHY, network_mode: 'lab' }

export const STRANGE_CODE: HealthBody = {
  ...HEALTHY,
  components: [part('database', 'ok', 'code_the_ui_does_not_know')],
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

// ---------------------------------------------------------------- F02: accounts (SYNTHETIC test data)
export const ME_ADMIN = { id: 'a0000000-0000-0000-0000-000000000001', username: 'demo.admin', display_name: 'SYNTHETIC Admin', role: 'admin' }
export const ME_ANALYST = { id: 'a0000000-0000-0000-0000-000000000002', username: 'demo.analyst1', display_name: 'SYNTHETIC Analyst One', role: 'analyst' }

const user = (id: string, username: string, display_name: string, role: string, extra: Record<string, unknown> = {}) => ({
  id, username, display_name, role, is_active: true, totp_enrolled: true, locked: false, locked_until: null,
  is_synthetic: true, created_at: '2026-12-12T08:00:00+00:00', ...extra,
})

export const USERS = [
  user(ME_ADMIN.id, 'demo.admin', 'SYNTHETIC Admin', 'admin'),
  user(ME_ANALYST.id, 'demo.analyst1', 'SYNTHETIC Analyst One', 'analyst'),
  user('a0000000-0000-0000-0000-000000000003', 'demo.analyst2', 'SYNTHETIC Analyst Two', 'analyst',
    { locked: true, locked_until: '2026-12-12T08:50:00+00:00' }),
  user('a0000000-0000-0000-0000-000000000004', 'demo.auditor', 'SYNTHETIC Auditor', 'auditor', { is_active: false }),
  user('a0000000-0000-0000-0000-000000000005', 'demo.reviewer2', 'SYNTHETIC Reviewer Two', 'reviewer', { totp_enrolled: false }),
]

export const ENROL_URI = 'otpauth://totp/THADAM:new.analyst?secret=JBSWY3DPEHPK3PXPK4ZQ6MRA&issuer=THADAM'

/** A reply: [body, status], or a function of the request (it may throw to act like a network failure). */
export type Reply = [unknown, number] | ((init: RequestInit | undefined) => Response | Promise<Response>)

/** Makes the fetch mock answer like the server, by "METHOD /path". Unknown routes answer 404. */
export function serve(fetchMock: { mockImplementation: (f: (u: string, i?: RequestInit) => Promise<Response>) => unknown },
  routes: Record<string, Reply>) {
  fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
    const reply = routes[`${init?.method ?? 'GET'} ${url}`]
    if (!reply) return jsonResponse({ detail: 'Not Found' }, 404)
    if (typeof reply === 'function') return reply(init)
    return reply[1] === 204 ? new Response(null, { status: 204 }) : jsonResponse(reply[0], reply[1])
  })
}
