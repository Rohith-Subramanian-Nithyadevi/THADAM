// Steps 3 and 4 of one complaint (redesign part 2): what was checked about its website, and the officer's decision.
// A website named by its address and by its domain is one website here; the server stores the decision for every record
// of it, or for none (app/worklist.py). The form and its rules are the ones of the case view.
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link, navigate } from '../app/router'
import { href } from '../app/routes'
import { getCapture, getCaptures, getRecord, getScore } from '../cases'
import { LevelBadge, useLabel } from '../components/CaseBits'
import { Badge } from '../ui/Badge'
import { ErrorState, LoadingState } from '../ui/States'
import { approveSite, decideSite, getComplaints, getComplaintSites, type ComplaintSite } from '../worklist'
import { Approval, DecisionForm, History } from './CasePage'
import SuggestionBox from './SuggestionBox'
import { Step } from './ComplaintStep'
import s from './Complaints.module.css'

const REASONS = 3

export default function WebsiteSteps({ complaint, batch, me, onSessionEnded }: { complaint: number; batch: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const [picked, setPicked] = useState<string | null>(null)
  const sites = useQuery({ queryKey: ['complaint-sites', complaint], queryFn: () => unwrap(getComplaintSites(complaint)) })
  if (sites.isError) return <ErrorState error={sites.error} onRetry={() => void sites.refetch()} />
  if (!sites.data) return <LoadingState lines={4} />
  const list = sites.data.websites
  if (list.length === 0) return <Step n={3} title={t('steps.check')}><p className="box body pad">{t('steps.no_site')}</p></Step>
  // Without a choice, the first website that still needs a decision.
  const site = list.find((w) => w.site === picked) ?? list.find((w) => w.step === 'to_decide') ?? list[0]
  return (
    <>
      <Step n={3} title={t('steps.check')}>
        {list.length > 1 && (
          <div className="tabs sub" role="group" aria-label={t('steps.which')}>
            {list.map((w) => (
              <button key={w.site} type="button" aria-pressed={w === site} onClick={() => setPicked(w.site)}>
                {w.site} <span className="small">({t(`list.status.${w.step}`)})</span></button>
            ))}
          </div>
        )}
        <Check key={site.record_id} site={site} />
      </Step>
      <Step n={4} title={t('steps.decide')}>
        <Decide key={site.record_id} complaint={complaint} batch={batch} site={site} me={me} onSessionEnded={onSessionEnded}
          last={list.every((w) => w === site || w.step !== 'to_decide')} />
      </Step>
    </>
  )
}

export function Check({ site }: { site: ComplaintSite }) {
  const { t } = useTranslation()
  const label = useLabel()
  // The stored reason names two kinds of report by their code; the same words as elsewhere are shown.
  const plain = (x: string) => x.replace(/\((previously_reported|under_monitoring)(, source [^)]*)?\)/, (_, code: string) => `(${t(`status_label.${code}`)})`)
  const best = site.records.find((r) => r.id === site.record_id)!
  const q = useQuery({ queryKey: ['score', best.website_id], queryFn: () => unwrap(getScore(best.website_id)) })
  const score = q.data?.score ?? null
  const visits = useQuery({ queryKey: ['captures', best.website_id], queryFn: () => unwrap(getCaptures(best.website_id)) })
  const visit = visits.data?.captures.find((v) => v.capture_id !== null)?.capture_id ?? null
  const seen = useQuery({ queryKey: ['capture', visit], enabled: visit !== null, queryFn: () => unwrap(getCapture(visit!)) })
  const shot = seen.data?.screenshot_sha256
  const unread = (score?.flags ?? []).filter((f) => f.applicable && f.result === null).length
  const flags = (score?.flags ?? []).filter((f) => f.applicable && f.result === true).sort((a, b) => b.weight - a.weight)
  return (
    <div className={`box body pad ${s.check}`}>
      <div className={s.shot}>
        {shot
          ? <img src={`/api/v1/blobs/${shot}`} alt={t('case.visit.shot_alt', { url: seen.data!.final_url ?? seen.data!.input_url })} />
          : <span className="small">{visits.isPending || (visit !== null && seen.isPending) ? t('steps.shot_wait')
            : visits.isError || seen.isError ? t('steps.shot_error')
              : seen.data ? t('steps.shot_none', { why: t(`outcome.${seen.data.outcome}`, { defaultValue: seen.data.outcome }) }) : t('steps.not_visited')}</span>}
      </div>
      <div>
        <h3 className={s.siteName}>{site.site} {score && <LevelBadge score={score} />}</h3>
        {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
        {q.isPending && <LoadingState lines={3} />}
        {q.data && !score && <p>{t('steps.not_checked')}</p>}
        {flags.length > 0 && (
          <ul className={s.reasons} aria-label={t('steps.reasons')}>
            {flags.slice(0, REASONS).map((f) => <li key={f.rule_code}>{plain(label.pick(f.reason_en, f.reason_ta))}</li>)}
          </ul>
        )}
        {score && flags.length === 0 && <p>{t('steps.no_flags')}</p>}
        {unread > 0 && <p className="small">{t('steps.unread', { n: unread })}</p>}
        <Link to={href('case', { id: site.record_id })}>{t('steps.full')}</Link>
      </div>
    </div>
  )
}

export function Decide({ complaint, batch, site, last, me, approveOnly = false, onSessionEnded }: {
  /** On Approvals: no AI suggestion and no decision form, only the approval. */
  approveOnly?: boolean
  complaint: number; batch: number; site: ComplaintSite; last: boolean; me: Me; onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const [again, setAgain] = useState(false)
  const client = useQueryClient()
  const rec = useQuery({ queryKey: ['record', site.record_id], queryFn: () => unwrap(getRecord(site.record_id)) })
  const next = useQuery({
    queryKey: ['next-complaint', batch, complaint], enabled: me.role !== 'auditor' && last,
    queryFn: () => unwrap(getComplaints({ show: 'to_decide', batch: String(batch), offset: 0 })),
  })
  const record = rec.data?.record
  if (rec.isError) return <ErrorState error={rec.error} onRetry={() => void rec.refetch()} />
  if (!record) return <LoadingState lines={3} />
  const following = next.data?.complaints.find((c) => c.id !== complaint)?.revision_id ?? null
  const done = () => {
    setAgain(false)
    for (const k of ['record', 'complaint-sites', 'complaints', 'next-complaint', 'approvals', 'dashboard']) void client.invalidateQueries({ queryKey: [k] })
  }
  return (
    <div className={`box body pad ${s.decide}`}>
      {!site.same && (
        <div className="warn2">{t('steps.differ')}
          <ul>{site.records.map((r) => <li key={r.id}><Link to={href('case', { id: r.id })}>{r.value}</Link>: {t(`case.state.${r.state}`)}</li>)}</ul>
        </div>
      )}
      {!approveOnly && <div className={s.state}>
        <h3>{site.site}</h3>
        <Badge tone={site.step === 'done' ? 'ok' : 'neutral'} family="review">{t(`list.status.${site.step}`)}</Badge>
        {record.decisions.length > 0 && <span>{t(`case.state.${record.state}`)}{record.website_type && <>: <b>{label.type(record.website_type)}</b></>}</span>}
      </div>}
      {me.role !== 'auditor' && (
        <Approval record={record} me={me} onDone={done} onSessionEnded={onSessionEnded}
          send={(d, remark) => approveSite(complaint, record.id, d, remark)} />
      )}
      {!approveOnly && <SuggestionBox record={record.id} me={me} onSessionEnded={onSessionEnded} />}
      {!approveOnly && me.role !== 'auditor' && (site.step === 'to_decide' || again ? (
        <DecisionForm key={record.decisions.length} record={record} next={last && following !== null ? { id: following, offset: 0 } : null}
          onNext={(to) => { done(); navigate(href('complaint', { id: to.id })) }} onDone={done} onSessionEnded={onSessionEnded}
          send={(body) => decideSite(complaint, record.id, body)} />
      ) : <button type="button" className="plain" onClick={() => setAgain(true)}>{t('steps.again')}</button>)}
      {record.decisions.length + record.approvals.length > (approveOnly ? 1 : 0) && <History record={record} />}
    </div>
  )
}
