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
