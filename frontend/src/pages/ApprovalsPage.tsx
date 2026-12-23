// Approvals (Reviewer): what waits for a second officer. On the left the waiting decisions, on the right the chosen one
// with the officer's reason and the website check, and Approve or Return. The server and the database refuse a Reviewer
// their own decision; here it is listed as needing another Reviewer.
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { allNotices } from '../audit'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { useLabel, when } from '../components/CaseBits'
import { listConfigs } from '../rules'
import { Badge } from '../ui/Badge'
import { Pager } from '../ui/DataTable'
import { PageHead } from '../ui/Info'
import { ErrorState, LoadingState } from '../ui/States'
import { APPROVALS_PAGE, getApprovals, getComplaintSites, type WaitingDecision } from '../worklist'
import { Check, Decide } from './WebsiteDecision'
import s from './Approvals.module.css'

const SHOWS = ['decisions', 'notices', 'rules'] as const
type Show = (typeof SHOWS)[number]

export default function ApprovalsPage({ me, onSessionEnded }: { me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const asked = search.get('show') as Show | null
  const show: Show = asked && SHOWS.includes(asked) ? asked : 'decisions'
  const offset = Math.max(0, Math.floor(Number(search.get('offset'))) || 0)
  const list = useQuery({ queryKey: ['approvals', offset], queryFn: () => unwrap(getApprovals(offset)), placeholderData: (p) => p })
  const notices = useQuery({ queryKey: ['notices-waiting'], queryFn: () => unwrap(allNotices()) })
  const rules = useQuery({ queryKey: ['rule-configs'], queryFn: () => unwrap(listConfigs()) })
  const waitingNotices = notices.data?.notices.filter((n) => n.state === 'awaiting_approval')
  const drafts = rules.data?.configs.filter((c) => c.state === 'draft')
  const count: Record<Show, number | undefined> = {
    decisions: list.data && list.data.can_approve + list.data.own_waiting, notices: waitingNotices?.length, rules: drafts?.length,
  }
  return (
    <>
      <PageHead title={t('appr.title')} info={[t('appr.what'), t('appr.own_rule')]} />
      <div className="tabs sub" role="group" aria-label={t('appr.show')}>
        {SHOWS.map((k) => (
          <button key={k} type="button" aria-pressed={show === k} onClick={() => setSearch({ show: k === 'decisions' ? null : k, offset: null, a: null }, { push: true })}>
            {t(`appr.f.${k}`)}{count[k] === undefined ? '' : ` (${count[k]!.toLocaleString('en-IN')})`}</button>
        ))}
      </div>
      {show === 'decisions' && (list.isError ? <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        : !list.data ? <LoadingState lines={6} />
          : list.data.approvals.length === 0 ? <p className="box body pad">{t('appr.none')}</p>
            : (
              <>
                <Decisions rows={list.data.approvals} me={me} onSessionEnded={onSessionEnded} />
                <Pager offset={offset} limit={APPROVALS_PAGE} shown={list.data.approvals.length} total={list.data.can_approve + list.data.own_waiting}
                  onPage={(o) => setSearch({ offset: o ? String(o) : null, a: null }, { push: true })} />
              </>
            ))}
      {show === 'notices' && (notices.isError ? <ErrorState error={notices.error} onRetry={() => void notices.refetch()} />
        : !waitingNotices ? <LoadingState lines={3} />
          : waitingNotices.length === 0 ? <p className="box body pad">{t('appr.no_notices')}</p> : (
            <ul className={s.plain}>{waitingNotices.map((n) => (
              <li key={n.id}><span><b>{n.ref_no}</b><span className="small">{n.created_by}, {when(n.created_at)}</span></span>
                {n.records[0] && <Link to={`${href('case', { id: n.records[0].record_id })}?tab=evidence`}>{t('appr.open_notice')}</Link>}</li>))}</ul>
          ))}
      {show === 'rules' && (rules.isError ? <ErrorState error={rules.error} onRetry={() => void rules.refetch()} />
        : !drafts ? <LoadingState lines={3} />
          : drafts.length === 0 ? <p className="box body pad">{t('appr.no_rules')}</p> : (
            <ul className={s.plain}>{drafts.map((c) => (
              <li key={c.id}><span><b>{t('appr.rule', { n: c.version })}</b><span className="small">{c.authored_by}, {when(c.created_at)}</span>{c.note && <span>{c.note}</span>}</span>
                <Link to={href('rules')}>{t('appr.open_rules')}</Link></li>))}</ul>
          ))}
    </>
  )
}

function Decisions({ rows, me, onSessionEnded }: { rows: WaitingDecision[]; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const { search } = useLocation()
  const chosen = rows.find((r) => String(r.record_id) === search.get('a')) ?? rows[0]
  return (
    <div className={s.split}>
      <ul className={s.list} aria-label={t('appr.waiting')}>
        {rows.map((r) => (
          <li key={r.record_id}>
            <button type="button" aria-current={r === chosen ? 'true' : undefined} onClick={() => setSearch({ a: String(r.record_id) })}>
              <b>{r.website}</b>
              <span>{r.type_ps ? label.pick(r.type_ps, r.type_ta ?? r.type_ps) : t(`case.state.${r.state}`)}</span>
              <span className="small">{r.decided_by}, {when(r.decided_at)}</span>
              {r.own && <Badge tone="unknown">{t('appr.own')}</Badge>}
            </button>
          </li>
        ))}
      </ul>
      <Chosen key={chosen.record_id} row={chosen} me={me} onSessionEnded={onSessionEnded} />
    </div>
  )
}

function Chosen({ row, me, onSessionEnded }: { row: WaitingDecision; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const sites = useQuery({ queryKey: ['complaint-sites', row.complaint_id], queryFn: () => unwrap(getComplaintSites(row.complaint_id)) })
  const site = sites.data?.websites.find((w) => w.records.some((r) => r.id === row.record_id))
  return (
    <section className={s.chosen} aria-label={t('appr.chosen', { site: row.website })}>
      <div className={`box body pad ${s.reason}`}>
        <h2>{t('appr.reason', { who: row.decided_by })}</h2>
        <p>{row.remarks || t('appr.no_reason')}</p>
        <Link to={href('complaint', { id: row.revision_id })}>{t('appr.complaint', { ack: row.ack_no })}</Link>
      </div>
      {sites.isError && <ErrorState error={sites.error} onRetry={() => void sites.refetch()} />}
      {sites.isPending && <LoadingState lines={5} />}
      {site && <Check site={site} />}
      {site && <Decide complaint={row.complaint_id} batch={0} site={{ ...site, record_id: row.record_id }} me={me} last={false} approveOnly onSessionEnded={onSessionEnded} />}
    </section>
  )
}
