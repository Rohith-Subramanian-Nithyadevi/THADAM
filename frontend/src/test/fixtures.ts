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
  network_setting: 'offline',
  components: [
    part('database', 'ok', 'db_ok', {}, 'PostgreSQL 16.16 (Debian 16.16-1.pgdg12+1)'),
    part('job_queue', 'ok', 'queue_ok', {}, 'Redis 8.2.13'),
    part('worker', 'ok', 'worker_ok', { count: 1 }, '1 worker(s) answered'),
    part('scheduler', 'ok', 'scheduler_ok', { seconds: 12 }, 'Last heartbeat 12 s ago'),
    part('language_model', 'down', 'llm_down', {}, 'No model runtime answered at http://host.docker.internal:11434/v1', false),
    part('ai_queue', 'ok', 'aiq_waiting', { count: 37 }, '37 complaint(s) waiting for the model', false),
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

export const LAB_MODE: HealthBody = { ...HEALTHY, network_mode: 'lab', network_setting: 'lab' }
export const ONLINE: HealthBody = { ...HEALTHY, network_mode: 'online', network_setting: 'online' }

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

// ---------------------------------------------------------------- F05: intake (SYNTHETIC test data)
export const ME_REVIEWER = { id: 'a0000000-0000-0000-0000-000000000005', username: 'demo.reviewer1', display_name: 'SYNTHETIC Reviewer One', role: 'reviewer' }
export const ME_AUDITOR = { id: 'a0000000-0000-0000-0000-000000000004', username: 'demo.auditor', display_name: 'SYNTHETIC Auditor', role: 'auditor' }

export const LIMITS = { max_bytes: 52428800, max_rows: 200000, real_data_allowed: false }

export const batch = (id: number, extra: Record<string, unknown> = {}) => ({
  id, file_name: `SYNTHETIC_NCRP_PLACEHOLDER_seed${id}_rows200.csv`, file_sha256: '370d5b15'.padEnd(64, 'c'),
  file_size: 128000, header_list: ['Acknowledgement_No', 'Complainant_Mobile'], mapping_profile_id: 1,
  state: 'completed', row_count: 200, ok_count: 200, quarantined_count: 0, error_count: 0,
  uploaded_at: '2026-12-12T05:35:00+00:00', completed_at: '2026-12-12T05:36:00+00:00', is_synthetic: true,
  uploaded_by: 'SYNTHETIC Analyst One', last_error: null, attempts: 1, pending_count: null, layout_known: false, ...extra,
})

export const BATCHES = [
  batch(11, { state: 'processing', row_count: 20000, ok_count: 0, pending_count: 17500, completed_at: null }),
  batch(12, { file_name: 'SYNTHETIC_district_layout_A.csv', state: 'mapping_required', mapping_profile_id: null,
    row_count: 0, ok_count: 0, header_list: ['Ack Number', 'Victim Phone', 'Details', 'Extra Column'], completed_at: null,
    uploaded_by: 'SYNTHETIC Reviewer One' }),
  batch(7, { state: 'completed_with_errors', ok_count: 195, quarantined_count: 5 }),
  batch(3),
  batch(2, { state: 'failed', ok_count: 0, row_count: 500, attempts: 3,
    last_error: 'Stopped after 3 attempts: OperationalError: server closed the connection' }),
]

export const FIELDS = {
  notice: 'PLACEHOLDER - NOT THE OFFICIAL SCHEMA',
  fields: [
    { code: 'Acknowledgement_No', label: 'Acknowledgement No', data_type: 'text', is_pii: false, is_placeholder: true },
    { code: 'Complainant_Mobile', label: 'Complainant Mobile', data_type: 'text', is_pii: true, is_placeholder: true },
    { code: 'Crime_Additional_Information', label: 'Crime Additional Information', data_type: 'text', is_pii: false, is_placeholder: true },
    { code: 'Current_NCRP_Status', label: 'Current NCRP Status', data_type: 'text', is_pii: false, is_placeholder: true },
  ],
}

const row = (row_no: number, state: string, extra: Record<string, unknown> = {}) => ({
  row_no, state, quarantine_reason: null, error: null, ack_no: `SYNTHETIC-20261201${String(row_no).padStart(5, '0')}`,
  complainant_mobile_mask: '******0101', complaint_revision_id: state === 'done' ? 1000 + row_no : null, ...extra,
})

export const ROWS = [
  row(2, 'done'),
  row(3, 'quarantined', { ack_no: null, complainant_mobile_mask: null, quarantine_reason: 'Acknowledgement_No is missing' }),
  row(4, 'quarantined', { complainant_mobile_mask: null,
    quarantine_reason: 'Cell in column Suspect_UPI_ID starts like a spreadsheet formula' }),
  row(6, 'quarantined', { complainant_mobile_mask: null,
    quarantine_reason: 'Cell in column Crime_Additional_Information is longer than 20000 characters' }),
]

export const NARRATIVE = {
  text: 'I paid Rs 2,000 to quickprofit.desk@labupi. Call me on [COMPLAINANT_MOBILE], mail [COMPLAINANT_EMAIL]. <b>bold?</b> - [COMPLAINANT_NAME]',
  redactions: { COMPLAINANT_MOBILE: 2, COMPLAINANT_EMAIL: 1, COMPLAINANT_NAME: 1 },
  lang: 'en', cleared_at: null,
  warning: "The complainant's own name, mobile number and e-mail were replaced. The text may still contain other people's personal data. Do not copy it outside THADAM.",
}
