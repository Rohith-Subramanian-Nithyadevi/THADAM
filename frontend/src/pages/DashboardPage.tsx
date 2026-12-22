// The Dashboard, one for each role (redesign 22 Dec, design document section 5). Order on every one: what to do first,
// four numbers, then the list. Every number of cases opens the list behind it. "Nothing waiting" is said in words. If
// the server does not answer, an error shows and never a zero. The Admin gets no case data (C19).
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { HealthResult, Me } from '../api'
import { unwrap } from '../api/query'
import { checkChain } from '../audit'
import { Link } from '../app/router'
import { href } from '../app/routes'
import { when } from '../components/CaseBits'
import { getDashboard, type AnalystDesk, type AuditorDesk, type CaseDashboard, type NextComplaint, type ReviewerDesk, type SystemDashboard } from '../today'
import { Badge, type Tone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { Message } from '../ui/Message'
import { ErrorState, LoadingState } from '../ui/States'
import s from './Dashboard.module.css'

export const REFRESH_MS = 60_000
const DAY_MS = 86_400_000
const q = (base: string, params: Record<string, string>) => `${base}?${new URLSearchParams(params).toString()}`
const rupees = (amount: string) => Number(amount).toLocaleString('en-IN', { maximumFractionDigits: 2 })
const whole = (n: number) => n.toLocaleString('en-IN')
const TONE: Record<string, Tone> = { critical: 'bad', high: 'bad', medium: 'warn', low: 'ok' }

export default function DashboardPage({ me, health, healthLoading }: { me: Me; health: HealthResult | null; healthLoading: boolean }) {
  const { t } = useTranslation()
  const dash = useQuery({ queryKey: ['dashboard'], queryFn: () => unwrap(getDashboard()), refetchInterval: REFRESH_MS })
  const d = dash.data
  const line = !d ? '' : d.view === 'system' ? t('dash.admin.what')
    : 'next' in d.desk ? (d.desk.complaints ? t('dash.analyst.what', { count: d.desk.complaints, n: whole(d.desk.complaints) }) : t('dash.analyst.none'))
      : 'can_approve' in d.desk ? (d.desk.can_approve ? t('dash.reviewer.what', { count: d.desk.can_approve, n: whole(d.desk.can_approve) }) : t('dash.reviewer.none'))
        : t('dash.auditor.what')
  return (
    <div className={s.page}>
      <div className={s.head}>
        <div><h1>{t('dash.title')}</h1><p>{line}</p></div>
        <div className={s.tools}>
          <span className="small" role="status">{dash.isFetching ? t('dash.reading') : d ? t('dash.read_at', { at: when(d.read_at) }) : ''}</span>
          <Button kind="secondary" onClick={() => void dash.refetch()} disabled={dash.isFetching}>{t('dash.again')}</Button>
          {me.role === 'analyst' && <Link to={href('intake')} className={s.go2}>{t('dash.analyst.upload')}</Link>}
        </div>
      </div>
      {dash.isPending && <LoadingState lines={6} />}
      {dash.isError && <ErrorState error={dash.error} onRetry={() => void dash.refetch()} />}
      {d?.view === 'cases' && 'next' in d.desk && <Analyst d={d} desk={d.desk} />}
      {d?.view === 'cases' && 'can_approve' in d.desk && <Reviewer d={d} desk={d.desk} />}
      {d?.view === 'cases' && 'week' in d.desk && <Auditor desk={d.desk} />}
      {d?.view === 'system' && <Admin d={d} health={health} loading={healthLoading} />}
    </div>
  )
}

function Level({ level }: { level: NextComplaint['level'] }) {
  const { t } = useTranslation()
  return <Badge tone={level ? TONE[level] : 'unknown'}>{level ? t(`dash.risk.${level}`) : t('risk.not_scored')}</Badge>
}

/** Four numbers. With an address the number opens its list; without one it is a plain fact. */
function Numbers({ items }: { items: { n: number; label: string; to?: string }[] }) {
  return (
    <ul className={s.nums}>
      {items.map(({ n, label, to }) => (
        <li key={label}>{to ? <Link to={to}><b>{whole(n)}</b> <span>{label}</span></Link> : <div><b>{whole(n)}</b> <span>{label}</span></div>}</li>
      ))}
    </ul>
  )
}

function First({ over, title, children, action, bad }: { over?: string; bad?: boolean; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <section className={s.first} data-tone={bad ? 'bad' : undefined} aria-labelledby="d-first">
      <div>
        {over && <p className="small">{over}</p>}
        <h2 id="d-first" className={s.big}>{title}</h2>
        {children}
      </div>
      {action}
    </section>
  )
}

function Watchlist({ m }: { m: CaseDashboard['monitoring'] }) {
  const { t } = useTranslation()
  return (
    <section aria-labelledby="d-watch">
      <h2 id="d-watch">{t('dash.watch.title')}</h2>
      <p>{m.open_alerts ? t('dash.watch.changes', { count: m.open_alerts }) : t('dash.watch.none')} {t('dash.watch.watched', { count: m.watched })}</p>
      <Link to={href('monitoring')}>{t('dash.watch.open')}</Link>
    </section>
  )
}

const within24h = (c: NextComplaint) => {
  if (!c.complaint_at || !c.incident_at) return false
  const gap = Date.parse(c.complaint_at) - Date.parse(c.incident_at)
  return gap >= 0 && gap <= DAY_MS
}

function Analyst({ d, desk }: { d: CaseDashboard; desk: AnalystDesk }) {
  const { t } = useTranslation()
  const queue = href('queue')
  const [top, ...rest] = desk.next
  const file = d.batches[0]
  return (
    <>
      {top && (
        <First over={t('dash.analyst.first')}
          title={top.amount ? t('dash.analyst.lost', { amount: rupees(top.amount), site: top.website }) : t('dash.analyst.no_loss', { site: top.website })}
          action={<Link to={href('case', { id: top.record_id })} className={s.go}>{t('dash.analyst.open')}</Link>}>
          <div className={s.why}>
            <Level level={top.level} />
            {top.returned && <Badge tone="warn">{t('dash.analyst.returned')}</Badge>}
            {desk.shared && <span>{t('dash.analyst.shared', { count: desk.shared.others, type: t(`indicator.${desk.shared.type}`, { defaultValue: desk.shared.type }) })}</span>}
            {within24h(top) && <span>{t('dash.analyst.fast')}</span>}
          </div>
          <p className="small">{top.ack_no}</p>
        </First>
      )}
      <Numbers items={[
        { n: d.review.to_decide, label: t('dash.analyst.n_decide'), to: q(queue, { step: 'to_decide' }) },
        { n: d.review.returned, label: t('dash.analyst.n_returned'), to: q(queue, { step: 'returned' }) },
        { n: d.review.further, label: t('dash.analyst.n_further'), to: q(queue, { step: 'further' }) },
        { n: file ? file.quarantined + file.errors : 0, label: t('dash.analyst.n_fix'), to: file ? q(href('intake_batch', { id: file.id }), { tab: 'rows' }) : href('intake') },
      ]} />
      <div className={s.two}>
        <div>
          {rest.length > 0 && (
            <>
              <h2 id="d-next">{t('dash.analyst.next')}</h2>
              <ul className={s.list} aria-labelledby="d-next">
                {rest.map((c) => (
                  <li key={c.record_id}>
                    <Link to={href('case', { id: c.record_id })}>
                      <span><b>{c.sub_category ?? c.category ?? c.ack_no}</b>
                        <span className={s.sub}>{[c.amount ? t('dash.analyst.amount', { amount: rupees(c.amount) }) : t('dash.analyst.amount_none'), c.complaint_at && when(c.complaint_at), c.district].filter(Boolean).join(', ')}</span></span>
                      <span>{c.website}</span>
                      <span><Level level={c.level} /></span>
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
          {desk.next.length > 0 && <Link to={q(queue, { step: 'to_decide' })}>{t('dash.analyst.all')}</Link>}
        </div>
        <aside>
          <section aria-labelledby="d-file">
            <h2 id="d-file">{t('dash.analyst.file')}</h2>
            {file ? (
              <>
                <p><Link to={href('intake_batch', { id: file.id })}>{file.file_name}</Link></p>
                <p>{t(`today.batch.${file.state}`, { defaultValue: file.state })}. {t('dash.analyst.file_rows', { ok: whole(file.ok), rows: whole(file.rows) })}</p>
              </>
            ) : <p>{t('dash.analyst.file_none')}</p>}
          </section>
          <Watchlist m={d.monitoring} />
        </aside>
      </div>
    </>
  )
}

function Reviewer({ d, desk }: { d: CaseDashboard; desk: ReviewerDesk }) {
  const { t, i18n } = useTranslation()
  const queue = href('queue')
  const [top] = desk.approvals
  const by = d.review.to_decide_by_level
  return (
    <>
      {top && (
        <First over={t('dash.reviewer.first')} title={t('dash.reviewer.decided', { site: top.website, who: top.decided_by })}
          action={<Link to={href('case', { id: top.record_id })} className={s.go}>{t('dash.reviewer.open')}</Link>}>
          <div className={s.why}><Level level={top.level} /><span>{t('dash.reviewer.waiting', { at: when(top.decided_at) })}</span></div>
        </First>
      )}
      {!top && d.notices.waiting_approval > 0 && (
        <First title={t('dash.reviewer.notices', { count: d.notices.waiting_approval })}
          action={<Link to={q(href('notices'), { state: 'awaiting_approval' })} className={s.go}>{t('dash.reviewer.notices_open')}</Link>} />
      )}
      <Numbers items={[
        { n: desk.can_approve, label: t('dash.reviewer.n_approve'), to: q(queue, { step: 'to_approve' }) },
        { n: d.notices.waiting_approval, label: t('dash.reviewer.n_notices'), to: q(href('notices'), { state: 'awaiting_approval' }) },
        { n: desk.rule_drafts, label: t('dash.reviewer.n_rules'), to: href('rules') },
        { n: by.critical + by.high, label: t('dash.reviewer.n_high'),
          // The list filters by one level; with both present it opens the whole list, which starts with the highest risk.
          to: q(queue, { step: 'to_decide', ...(by.critical && by.high ? {} : { level: by.critical ? 'critical' : 'high' }) }) },
      ]} />
      <div className={s.two} data-solo={top || desk.own_waiting ? undefined : true}>
        <div hidden={!top && !desk.own_waiting}>
          {desk.approvals.length > 0 && (
            <>
              <h2 id="d-wait">{t('dash.reviewer.list')}</h2>
              <ul className={s.list} aria-labelledby="d-wait">
                {desk.approvals.map((a) => (
                  <li key={a.record_id}>
                    <Link to={href('case', { id: a.record_id })}>
                      <span><b>{a.website}</b><span className={s.sub}>{a.decided_by}, {when(a.decided_at)}</span></span>
                      <span>{(i18n.language === 'ta' ? a.type_ta : a.type_ps) ?? t(`case.state.${a.state}`, { defaultValue: a.state })}</span>
                      <span><Level level={a.level} /></span>
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
          {desk.own_waiting > 0 && <p className="small">{t('dash.reviewer.own', { count: desk.own_waiting })}</p>}
        </div>
        <aside>
          <section aria-labelledby="d-grow">
            <h2 id="d-grow">{t('dash.reviewer.growing')}</h2>
            {desk.growing.length === 0 ? <p>{t('dash.reviewer.grew_none')}</p> : desk.growing.map((g) => (
              <div key={g.id}>
                <Link to={q(href('campaigns'), { id: String(g.id) })}>{g.code}</Link>
                <p>{t('dash.reviewer.grew', { count: g.added, total: g.websites })}</p>
              </div>
            ))}
          </section>
          <Watchlist m={d.monitoring} />
        </aside>
      </div>
    </>
  )
}

function Auditor({ desk }: { desk: AuditorDesk }) {
  const { t } = useTranslation()
  const client = useQueryClient()
  const check = useMutation({ mutationFn: () => unwrap(checkChain()), onSuccess: () => client.invalidateQueries({ queryKey: ['dashboard'] }) })
  const { chain, week } = desk
  return (
    <>
      <First bad={chain?.valid === false} title={t(!chain ? 'dash.auditor.never' : chain.valid ? 'dash.auditor.ok' : 'dash.auditor.bad')}
        action={<Button onClick={() => check.mutate()} disabled={check.isPending}>{t(check.isPending ? 'dash.auditor.checking' : 'dash.auditor.check')}</Button>}>
        <p>{chain ? t('dash.auditor.checked', { n: whole(chain.checked), at: when(chain.at) }) : t('dash.auditor.never_text')}</p>
        {check.isError && <Message tone="error">{t('dash.auditor.failed')}</Message>}
      </First>
      <h2 style={{ margin: '28px 0 -12px' }}>{t('dash.auditor.week')}</h2>
      <Numbers items={[
        { n: week.decisions, label: t('dash.auditor.n_decisions') }, { n: week.approvals, label: t('dash.auditor.n_approvals') },
        { n: week.text_opened, label: t('dash.auditor.n_text') }, { n: week.refused, label: t('dash.auditor.n_refused') },
      ]} />
      <div className={s.two}>
        <div>
          <h2 id="d-files">{t('dash.auditor.files')}</h2>
          {desk.bundles.length === 0 ? <p>{t('dash.auditor.files_none')}</p> : (
            <ul className={s.list} aria-labelledby="d-files">
              {desk.bundles.map((b) => <li key={b.id}><Link to={q(href('case', { id: b.record_id }), { tab: 'evidence' })}><b>{b.website}</b><span>{when(b.created_at)}</span></Link></li>)}
            </ul>
          )}
          <Link to={href('verify')}>{t('dash.auditor.verify')}</Link>
        </div>
        <aside>
          <section aria-labelledby="d-look">
            <h2 id="d-look">{t('dash.auditor.look')}</h2>
            <p>{week.failed_sign_ins ? t('dash.auditor.signins', { count: week.failed_sign_ins }) : t('dash.auditor.signins_none')}</p>
            <p>{desk.most_opened ? t('dash.auditor.most', { name: desk.most_opened.name, count: desk.most_opened.count }) : t('dash.auditor.most_none')}</p>
            <Link to={href('audit')}>{t('dash.auditor.log')}</Link>
          </section>
        </aside>
      </div>
    </>
  )
}

function Admin({ d, health, loading }: { d: SystemDashboard; health: HealthResult | null; loading: boolean }) {
  const { t } = useTranslation()
  const body = health?.kind === 'answer' ? health.body : null
  const attention = body?.components.filter((p) => p.status !== 'ok') ?? []
  const title = loading ? 'reading' : !body ? 'unknown' : body.status === 'ok' ? 'ok' : 'bad'
  return (
    <>
      <First bad={title === 'bad'} title={t(`dash.admin.${title}`)} action={<Link to={href('health')} className={s.go}>{t('dash.admin.open')}</Link>}>
        {attention.length > 0 && (
          <ul className={s.parts}>
            {attention.map((p) => {
              const part = t(`health.part.${p.name}`, { defaultValue: t('health.part.other') })
              return <li key={p.name}>{p.required ? part : t('dash.admin.optional', { part })}: {t(`status.${p.status}`)}</li>
            })}
          </ul>
        )}
      </First>
      <Numbers items={[
        { n: d.desk.accounts.locked, label: t('dash.admin.n_locked'), to: href('users') },
        { n: d.desk.accounts.not_set_up, label: t('dash.admin.n_unset'), to: href('users') },
        { n: d.ai.waiting, label: t('dash.admin.n_ai'), to: href('health') },
        { n: d.batches.by_state.failed ?? 0, label: t('dash.admin.n_stopped') },
      ]} />
      <div className={s.two}>
        <section aria-labelledby="d-mode">
          <h2 id="d-mode">{t('dash.admin.mode')}</h2>
          <p>{body?.network_mode && t('dash.admin.mode_now', { mode: t(`health.net.${body.network_mode}`) })} {d.desk.mode_since ? t('dash.admin.mode_since', { at: when(d.desk.mode_since) }) : t('dash.admin.mode_never')}</p>
        </section>
        <aside><section aria-labelledby="d-lists"><h2 id="d-lists">{t('dash.admin.lists')}</h2><Link to={href('blacklists')}>{t('dash.admin.lists_open')}</Link></section></aside>
      </div>
    </>
  )
}
