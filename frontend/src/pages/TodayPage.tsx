// Stage 7 (Stage 2 design S2, W1; DECISIONS C59): Today, the home page. What needs a person now, in counts that each
// open the list behind them, already filtered (B4). No chart that leads nowhere. The Admin sees system counts only
// (no case data, C19). Counts say when they were read; they refresh every minute and on "Read again".
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link } from '../app/router'
import { canOpen, href } from '../app/routes'
import { when } from '../components/CaseBits'
import { getDashboard, type CaseDashboard, type SystemDashboard, type Visits } from '../today'
import { Badge, type Tone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { ErrorState, LoadingState } from '../ui/States'
import s from './Today.module.css'

const LEVEL_TONE: Record<string, Tone> = { critical: 'bad', high: 'bad', medium: 'warn', low: 'ok', not_scored: 'unknown' }
export const REFRESH_MS = 60_000

const q = (base: string, params: Record<string, string>) => `${base}?${new URLSearchParams(params).toString()}`

export default function TodayPage({ me }: { me: Me }) {
  const { t } = useTranslation()
  const dash = useQuery({ queryKey: ['dashboard'], queryFn: () => unwrap(getDashboard()), refetchInterval: REFRESH_MS })
  const d = dash.data
  return (
    <div className={s.page}>
      <h1>{t('today.title')}</h1>
      <p className="what">{me.role === 'admin' ? t('today.what_admin') : t('today.what')}</p>
      <div className={s.readBar}>
        <span className="small" role="status">
          {dash.isFetching ? t('today.reading') : d ? t('today.read_at', { at: when(d.read_at) }) : ''}
        </span>
        <Button kind="secondary" size="sm" onClick={() => void dash.refetch()} disabled={dash.isFetching}>{t('today.again')}</Button>
      </div>
      {dash.isPending && <LoadingState lines={6} />}
      {dash.isError && <ErrorState error={dash.error} onRetry={() => void dash.refetch()} />}
      {d && d.view === 'cases' && <CaseCards d={d} me={me} />}
      {d && d.view === 'system' && <SystemCards d={d} />}
    </div>
  )
}

function Card({ title, id, children }: { title: string; id: string; children: ReactNode }) {
  return (
    <section className={s.card} aria-labelledby={id}>
      <h2 id={id} className={s.cardTitle}>{title}</h2>
      {children}
    </section>
  )
}

/** One count that opens its list. A zero is still a link: an empty list says so in words. */
function Count({ n, label, to }: { n: number; label: string; to: string }) {
  return (
    <Link to={to} className={s.count}>
      <b className={s.num}>{n}</b> <span>{label}</span>
    </Link>
  )
}

function CaseCards({ d, me }: { d: CaseDashboard; me: Me }) {
  const { t } = useTranslation()
  const r = d.review
  const levels = (['critical', 'high', 'medium', 'low', 'not_scored'] as const).filter((k) => r.to_decide_by_level[k] > 0)
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  const queue = href('queue')
  return (
    <div className={s.grid}>
      <div className={s.wide}>
        <Card title={officer ? t('today.needs_you') : t('today.needs_person')} id="t-needs">
          <ul className={s.lines}>
            <li>
              <Count n={r.to_decide} label={t('today.to_decide', { count: r.to_decide })} to={q(queue, { step: 'to_decide' })} />
              {levels.length > 0 && (
                <ul className={s.levels} aria-label={t('today.by_level')}>
                  {levels.map((k) => (
                    <li key={k}>
                      <Link to={q(queue, { step: 'to_decide', level: k })} className={s.chip}>
                        <Badge tone={LEVEL_TONE[k]}>{k === 'not_scored' ? t('risk.not_scored') : t(`risk.level.${k}`)}</Badge>
                        <span className={s.num}>{r.to_decide_by_level[k]}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </li>
            <li><Count n={r.to_approve} label={me.role === 'reviewer' ? t('today.to_approve_you', { count: r.to_approve }) : t('today.to_approve', { count: r.to_approve })} to={q(queue, { step: 'to_approve' })} /></li>
            <li><Count n={r.returned} label={t('today.returned', { count: r.returned })} to={q(queue, { step: 'returned' })} /></li>
            <li><Count n={r.further} label={t('today.further', { count: r.further })} to={q(queue, { step: 'further' })} /></li>
          </ul>
          <p className="small">{t('today.done_all', { done: r.done, all: r.all })}</p>
        </Card>
      </div>

      <Card title={t('today.files')} id="t-files">
        {d.batches.length === 0 ? <p>{t('today.no_files')}</p> : (
          <ul className={s.files}>
            {d.batches.map((b) => (
              <li key={b.id}>
                {canOpen(me.role, 'intake_batch')
                  ? <Link to={href('intake_batch', { id: b.id })} className="mono wrap">{b.file_name}</Link>
                  : <span className="mono wrap">{b.file_name}</span>}
                <div className="small">
                  {t(`today.batch.${b.state}`, { defaultValue: b.state })}
                  {' · '}{t('today.rows', { count: b.rows, ok: b.ok })}
                  {b.quarantined + b.errors > 0 && <> {' · '}{t('today.rows_not_saved', { count: b.quarantined + b.errors })}</>}
                  {' · '}{when(b.uploaded_at)}{b.synthetic && <> {' · '}{t('case.synthetic')}</>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {canOpen(me.role, 'intake') && <p><Link to={href('intake')}>{t('today.open_intake')}</Link></p>}
      </Card>

      <Card title={t('today.watching')} id="t-watch">
        <ul className={s.lines}>
          <li><Count n={d.monitoring.open_alerts} label={t('today.alerts', { count: d.monitoring.open_alerts })} to={href('monitoring')} />
            {d.monitoring.open_alerts > 0 && (
              <span className="small"> ({(['high', 'medium', 'low'] as const).filter((k) => d.monitoring.by_level[k] > 0)
                .map((k) => `${d.monitoring.by_level[k]} ${t(`monitoring.level.${k}`)}`).join(', ')})</span>
            )}
          </li>
          <li><Count n={d.monitoring.watched} label={t('today.watched', { count: d.monitoring.watched })} to={q(href('monitoring'), { tab: 'watched' })} /></li>
        </ul>
        {d.monitoring.next_check_at && <p className="small">{t('today.next_check', { at: when(d.monitoring.next_check_at) })}</p>}
      </Card>

      <Card title={t('today.notices')} id="t-notices">
        <ul className={s.lines}>
          <li><Count n={d.notices.waiting_approval} label={t('today.notices_waiting', { count: d.notices.waiting_approval })}
            to={q(href('notices'), { state: 'awaiting_approval' })} /></li>
        </ul>
      </Card>

      <VisitsCard v={d.visits} linked />
      <AiCard waiting={d.ai.waiting} />
    </div>
  )
}

function VisitsCard({ v, linked }: { v: Visits; linked: boolean }) {
  const { t } = useTranslation()
  const outcomes = Object.entries(v.by_outcome)
  return (
    <Card title={t('today.could_not')} id="t-visits">
      <p>{t('today.visits', { failed: v.failed, ok: v.succeeded })}</p>
      {outcomes.length > 0 && (
        <ul className={s.outcomes}>
          {outcomes.map(([o, n]) => (
            <li key={o}>
              {linked
                ? <Link to={q(href('websites'), { visit: o })}>{t(`outcome.${o}`, { defaultValue: o })}: {n}</Link>
                : <span>{t(`outcome.${o}`, { defaultValue: o })}: {n}</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="small">{linked ? t('today.unknown_note') : t('today.unknown_short')}</p>
    </Card>
  )
}

function AiCard({ waiting }: { waiting: number }) {
  const { t } = useTranslation()
  return (
    <Card title={t('today.ai')} id="t-ai">
      <p>{waiting === 0 ? t('today.ai_none') : t('today.ai_waiting', { count: waiting })}</p>
      <p><Link to={href('health')}>{t('today.open_health')}</Link></p>
    </Card>
  )
}

function SystemCards({ d }: { d: SystemDashboard }) {
  const { t } = useTranslation()
  const states = Object.entries(d.batches.by_state)
  return (
    <div className={s.grid}>
      <Card title={t('today.files')} id="t-files">
        {states.length === 0 ? <p>{t('today.no_files')}</p> : (
          <ul className={s.outcomes}>
            {states.map(([st, n]) => <li key={st}>{t(`today.batch.${st}`, { defaultValue: st })}: {n}</li>)}
          </ul>
        )}
        {d.batches.last && (
          <p className="small">{t('today.last_file', { state: t(`today.batch.${d.batches.last.state}`, { defaultValue: d.batches.last.state }), at: when(d.batches.last.uploaded_at) })}</p>
        )}
        <p className="small">{t('today.admin_no_cases')}</p>
      </Card>
      <VisitsCard v={d.visits} linked={false} />
      <AiCard waiting={d.ai.waiting} />
    </div>
  )
}
