// F15 Case view: one complaint x one website (wireframe 04). Score and reasons first, evidence one click away, and the
// human decision always on the right. The AI's suggestion and the score are advice; only people decide.
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useQueryClient } from '@tanstack/react-query'
import { readNarrative, type Call, type Me, type Narrative } from '../api'
import {
  approveRecord, askCapture, askIntel, decide, getCapture, getCaptures, getCorrelation,
  getFraudTypes, getIndicators, getIntel, getRecord, getScore, getWebsiteTypes, QUEUE_PAGE, type Capture, type CaptureRow,
  type CaseRecord, type Correlation, type EvidenceFile, type Flag, type FraudTypes, type IndicatorRow, type Intel, type Score,
  type WebsiteType, uploadEvidence,
} from '../cases'
import { StatusBadge, useLabel, Value, when } from '../components/CaseBits'
import { RiskFacts } from '../ui/RiskFacts'
import { Loading, useLoad, useRefusal } from '../components/load'
import BlacklistBox from './BlacklistBox'
import WatchBox from './WatchBox'
import InvestigatorBox from './InvestigatorBox'
import EvidenceTab from './EvidenceTab'
import FlagTable from './FlagTable'
import OutputTab from './OutputTab'
import PaymentTab from './PaymentTab'
import RiskProfileTable from './RiskProfileTable'
import SuggestionBox from './SuggestionBox'
import { SideBySide } from '../ui/SideBySide'
import { Hash } from '../ui/Hash'
import { Link, navigate, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { filterOf, searchOf, useQueue, useQueuePage } from './QueuePage'
import { neighbours, pagesNeeded, type Neighbour } from '../app/neighbours'
import { WithInfo } from '../ui/Info'

// Side by side only where the names are spelled alike (Stage 5). A brand lure or a picture/page match has nothing to
// line up letter by letter.
const SPELLING = ['tld_variant', 'edit_distance', 'jaro_winkler', 'confusable_skeleton', 'permutation']

const TABS = ['reasons', 'payment', 'visit', 'domain', 'complaint', 'evidence', 'record'] as const
type Tab = (typeof TABS)[number]
const FINAL = ['confirmed', 'modified', 'rejected', 'benign_false_positive']
const KEEP = ['add_remark', 'record_evidence']

/** Keys after G that open a tab (Stage 2 design W7). */
const TAB_KEYS: Record<string, Tab> = { r: 'reasons', p: 'payment', v: 'visit', d: 'domain', c: 'complaint', e: 'evidence', o: 'record' }

/** True while the officer is typing, so single-letter keys never fire. Radio buttons and check boxes are not typing. */
export function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT') return true
  return target.tagName === 'INPUT' && !['radio', 'checkbox', 'button', 'submit', 'reset'].includes((target as HTMLInputElement).type)
}

export default function CasePage({ id, me, queueSearch = null, onQueueSearch, onBack, onSessionEnded }: {
  id: number
  me: Me
  /** The queue list the officer came from (its address query), for "Case 3 of 14" and Previous / Next. */
  queueSearch?: string | null
  /** Told when Previous / Next goes to another page of that list. */
  onQueueSearch?: (search: string) => void
  onBack: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const { search } = useLocation()
  const asked = search.get('tab') as Tab | null
  const tab: Tab = asked && TABS.includes(asked) ? asked : 'reasons'
  const setTab = useCallback((x: Tab) => setSearch({ tab: x === 'reasons' ? null : x }), [])
  const rec = useLoad(useCallback(() => getRecord(id), [id]), onSessionEnded)
  const record = rec.data?.record ?? null
  const site = record?.website.id ?? 0

  // Where this case sits in the list the officer is working through. Same question as the queue screen, asked once.
  const filter = filterOf(new URLSearchParams(queueSearch ?? ''))
  const list = useQueue(filter, queueSearch !== null)
  const rows = list.data?.records ?? []
  const ids = rows.map((r) => r.id)
  const need = pagesNeeded(id, ids, filter.offset, QUEUE_PAGE)
  const ready = !!list.data && !list.isPlaceholderData
  const before = useQueuePage({ ...filter, offset: Math.max(0, filter.offset - QUEUE_PAGE) }, ready && need.before)
  const after = useQueuePage({ ...filter, offset: filter.offset + QUEUE_PAGE }, ready && need.after)
  const place = neighbours(id, filter.offset, QUEUE_PAGE, need.before ? before : [], ids, need.after ? after : [])
  const prev = place?.prev ?? null
  const next = place?.next ?? null
  const total = list.data ? list.data.counts[filter.step as keyof typeof list.data.counts] : undefined
  const go = (to: Neighbour) => {
    if (to.offset !== filter.offset) onQueueSearch?.(searchOf({ ...filter, offset: to.offset }))
    navigate(href('case', { id: to.id }))
  }
  const goRef = useRef(go)
  goRef.current = go
  const nav = useRef({ prev, next })
  nav.current = { prev, next }
  const [help, setHelp] = useState(false)

  // J next, K previous, G then a letter opens a tab, ? lists the keys. Never while typing; every key has a button too.
  useEffect(() => {
    let afterG = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return
      const k = e.key.toLowerCase()
      if (afterG) {
        afterG = false
        const x = TAB_KEYS[k]
        if (x) { e.preventDefault(); setTab(x) }
        return
      }
      if (k === 'g') { afterG = true; clearTimeout(timer); timer = setTimeout(() => { afterG = false }, 1500); return }
      if (k === 'j' && nav.current.next) { e.preventDefault(); goRef.current(nav.current.next) }
      else if (k === 'k' && nav.current.prev) { e.preventDefault(); goRef.current(nav.current.prev) }
      else if (e.key === '?') { e.preventDefault(); setHelp((h) => !h) }
    }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); clearTimeout(timer) }
  }, [setTab])

  return (
    <div className="case">
      <p className="back">{queueSearch !== null ? <button type="button" className="linkish" onClick={onBack}>{t('nav.queue')}</button>
        : <Link to={record ? href('complaint', { id: record.complaint.revision_id }) : href('complaints')}>{t(record ? 'case.to_complaint' : 'nav.intake')}</Link>}</p>
      <div className="casenav" role="group" aria-label={t('case.nav.label')}>
        {place && (
          <>
            <span>{t('case.nav.position', { n: place.position.toLocaleString('en-US'),
              total: (total ?? rows.length).toLocaleString('en-US'), list: t(`queue.step.${filter.step}`) })}</span>
            <button type="button" className="plain" disabled={prev === null} onClick={() => prev !== null && go(prev)}>
              {t('case.nav.prev')} <kbd>K</kbd></button>
            <button type="button" className="plain" disabled={next === null} onClick={() => next !== null && go(next)}>
              {t('case.nav.next')} <kbd>J</kbd></button>
          </>
        )}
        <button type="button" className="linkish" aria-expanded={help} onClick={() => setHelp((h) => !h)}>{t('case.keys.button')}</button>
      </div>
      {help && <Shortcuts canDecide={me.role !== 'auditor'} onClose={() => setHelp(false)} />}
      {!record && (rec.error?.status === 404
        ? <p className="err" role="alert">{t('case.not_found')}</p>
        : <Loading state={rec} />)}
      {record && (
        <div className="cols">
          <div className="left">
            <h1 className="mono site">{record.website.value}</h1>
            <p className="small"><a href={`/websites/${record.website.id}`}>{t('site.open_profile')}</a></p>
            <p className="what small">
              {t('case.meta', { ack: record.complaint.ncrp_ack_no })}
              {record.complaint.synthetic && <> · <b>{t('case.synthetic')}</b></>}
            </p>
            <Summary key={site} site={site} onSessionEnded={onSessionEnded}>
              {(score, reloadScore) => (
                <>
                  <div className="tabs" role="group" aria-label={t('case.parts')}>
                    {TABS.map((x) => (
                      <button key={x} type="button" aria-pressed={tab === x} onClick={() => setTab(x)}>{t(`case.tab.${x}`)}</button>
                    ))}
                  </div>
                  {tab === 'reasons' && <Reasons site={site} score={score} me={me} onChanged={reloadScore} onSessionEnded={onSessionEnded} />}
                  {tab === 'payment' && <PaymentTab site={site} me={me} onChanged={reloadScore} onSessionEnded={onSessionEnded} />}
                  {tab === 'visit' && <Visit site={site} me={me} onSessionEnded={onSessionEnded} />}
                  {tab === 'domain' && <Domain site={site} me={me} onSessionEnded={onSessionEnded} />}
                  {tab === 'complaint' && <Complaint record={record} onSessionEnded={onSessionEnded} />}
                  {tab === 'record' && <OutputTab record={record.id} onSessionEnded={onSessionEnded} />}
                  {tab === 'evidence' && <EvidenceTab record={record} me={me} onSessionEnded={onSessionEnded} />}
                </>
              )}
            </Summary>
          </div>
          <aside className="right" aria-label={t('case.review')}>
            <section className="box panel">
              <h2>{t('case.review')}</h2>
              <div className="body">
                <p className="state"><b>{t(`case.state.${record.state}`)}</b>
                  {record.website_type && <><br />{label.type(record.website_type)}</>}
                  {record.fraud_type && <><br /><span className="small">{label.pick(record.fraud_type.label, record.fraud_type.label_ta)}</span></>}
                </p>
                {record.approval.state !== 'none' && (
                  <p className={record.approval.state === 'returned' ? 'warn2' : 'small'}>
                    {t(`case.approval.${record.approval.state}`, { by: record.approval.by ?? '', when: when(record.approval.at) })}
                    {record.approval.remark && <><br />{record.approval.remark}</>}
                  </p>
                )}
                <SuggestionBox key={record.id} record={record.id} me={me} onSessionEnded={onSessionEnded} />
                {me.role !== 'auditor' && (
                  <>
                    <Approval record={record} me={me} onDone={() => void rec.reload()} onSessionEnded={onSessionEnded} />
                    <DecisionForm key={record.decisions.length} record={record} next={next} onNext={go}
                      onDone={() => void rec.reload()} onSessionEnded={onSessionEnded} />
                  </>
                )}
              </div>
            </section>
            <ActPanel record={record} onGo={setTab} />
            <History record={record} />
          </aside>
        </div>
      )}
    </div>
  )
}

function Shortcuts({ canDecide, onClose }: { canDecide: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const keys: [string, string][] = [
    ['J', t('case.keys.next')], ['K', t('case.keys.prev')],
    ['G R / P / V / D / C / E / O', t('case.keys.tabs')],
    ...(canDecide ? [['1 – 7', t('case.keys.pick')], ['Ctrl + Enter', t('case.keys.save_next')]] as [string, string][] : []),
    ['?', t('case.keys.help')],
  ]
  return (
    <section className="box body pad keys" aria-labelledby="keys-title">
      <WithInfo about={t('case.keys.title')} info={t('case.keys.note')}><h2 id="keys-title" className="part">{t('case.keys.title')}</h2></WithInfo>
      <dl>{keys.map(([k, what]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{what}</dd></div>)}</dl>
      <button type="button" className="plain" onClick={onClose}>{t('case.keys.close')}</button>
    </section>
  )
}

/** What can be done once the decision is approved. Enforcement-type steps (the notice) appear only after a second
 * person approved; until then the panel says why. Sealing evidence and watching the site are open at any time. */
function ActPanel({ record, onGo }: { record: CaseRecord; onGo: (tab: Tab) => void }) {
  const { t } = useTranslation()
  const approved = record.approval.state === 'approved'
  const why = record.approval.state === 'pending' ? 'pending' : record.approval.state === 'returned' ? 'returned'
    : FINAL.includes(record.state) ? 'pending' : 'undecided'
  return (
    <section className="box panel" aria-labelledby="act-title">
      <h2 id="act-title">{t('case.act.title')}</h2>
      <div className="body">
        {approved
          ? <p className="small">{t('case.act.ready')}</p>
          : <p className="small">{t(`case.act.why.${why}`)}</p>}
        <div className="rowacts">
          <button type="button" className="plain" onClick={() => onGo('evidence')}>{t('case.act.seal')}</button>
          {approved && <button type="button" className="plain" onClick={() => onGo('evidence')}>{t('case.act.notice')}</button>}
          <button type="button" className="plain" onClick={() => onGo('domain')}>{t('case.act.watch')}</button>
        </div>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- the numbers

function Summary({ site, onSessionEnded, children }: {
  site: number
  onSessionEnded: () => void
  children: (score: Score | null, reload: () => void) => ReactNode
}) {
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => getScore(site), [site]), onSessionEnded)
  const corr = useLoad(useCallback(() => getCorrelation(site), [site]), onSessionEnded)
  const score = state.data?.score ?? null
  return (
    <>
      <div className="box numbers">
        {state.data ? <RiskFacts score={score} /> : <Loading state={state} />}
        {corr.data && (
          <div className="stat">
            <StatusBadge status={corr.data.status.primary} />
            {corr.data.status.secondary.map((s) => <StatusBadge key={s} status={s} />)}
            <span className="small">{t('case.n.reports', { n: corr.data.reports.complaints })}</span>
          </div>
        )}
      </div>
      {score?.hard_rule_code && <p className="warn2">{t('case.hard_rule', { code: score.hard_rule_code })}</p>}
      {state.data && children(score, () => void state.reload())}
      {state.error !== null && children(null, () => void state.reload())}
    </>
  )
}

// ---------------------------------------------------------------- reasons (the rule outcomes)

type Kind = 'found' | 'not_found' | 'unknown' | 'not_applicable'
const kindOf = (f: Flag): Kind => (!f.applicable ? 'not_applicable' : f.result === true ? 'found' : f.result === false ? 'not_found' : 'unknown')
const KINDS: Kind[] = ['found', 'unknown', 'not_found', 'not_applicable']

export function Reasons({ site, score, me, onChanged, onSessionEnded }: {
  site: number
  score: Score | null
  me: Me
  onChanged: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<Kind | 'all'>('found')
  if (!score) return <p className="box body pad">{t('case.no_score')}</p>
  return (
    <section>
      <div className="tabs sub" role="group" aria-label={t('case.kinds')}>
        {KINDS.map((k) => (
          <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>
            {t(`case.kind.${k}`)} ({score.flags.filter((f) => kindOf(f) === k).length})
          </button>
        ))}
        <button type="button" aria-pressed={kind === 'all'} onClick={() => setKind('all')}>{t('profile.button')}</button>
      </div>
      {kind === 'all' ? <RiskProfileTable site={site} onSessionEnded={onSessionEnded} /> : <FlagTable flags={score.flags.filter((f) => kindOf(f) === kind)} name={t(`case.kind.${kind}`)}
        empty={t(`case.kind_empty.${kind}`)} me={me} onChanged={onChanged} onSessionEnded={onSessionEnded} />}
      <p className="small">{t('case.score_note', { version: score.config.version, when: when(score.computed_at) })}
        {!score.config.active && <> {t('case.old_config')}</>}</p>
    </section>
  )
}

// ---------------------------------------------------------------- website visit (F09 capture)

function Ask({ ask, name, me, onAsked, onSessionEnded }: {
  ask: () => Promise<Call<{ fresh: boolean }>>
  name: string
  me: Me
  onAsked: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const [msg, setMsg] = useState<string | null>(null)
  if (me.role === 'auditor') return null
  const go = async () => {
    const r = await ask()
    if (r.kind === 'signed_out') return onSessionEnded()
    setMsg(r.kind === 'ok' ? t(r.value.fresh ? 'case.asked' : 'case.asked_before') : refusal(r))
    onAsked()
  }
  return (
    <p className="askrow">
      <button type="button" className="plain" onClick={() => void go()}>{name}</button>{' '}
      <button type="button" className="linkish" onClick={onAsked}>{t('case.refresh')}</button>{' '}
      {msg && <span className="small" role="status">{msg}</span>}
    </p>
  )
}

export function Visit({ site, me, onSessionEnded }: { site: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const list = useLoad(useCallback(() => getCaptures(site), [site]), onSessionEnded)
  const [pick, setPick] = useState<number | null>(null)
  const done = (list.data?.captures ?? []).filter((c): c is CaptureRow & { capture_id: number } => c.capture_id !== null)
  const waiting = (list.data?.captures ?? []).some((c) => c.capture_id === null && c.state !== 'failed')
  const shown = pick ?? done.find((c) => c.outcome === 'success')?.capture_id ?? done[0]?.capture_id ?? null
  return (
    <section>
      <Ask ask={() => askCapture(site)} name={t('case.visit.again')} me={me} onAsked={() => void list.reload()} onSessionEnded={onSessionEnded} />
      <Loading state={list}>
        {waiting && <p className="small">{t('case.visit.waiting')}</p>}
        {done.length === 0 && !waiting && <p className="box body pad">{t('case.visit.none')}</p>}
        {done.length > 1 && (
          <p>
            <label htmlFor="visit-pick">{t('case.visit.pick')}</label>
            <select id="visit-pick" className="field narrow" value={shown ?? ''} onChange={(e) => setPick(Number(e.target.value))}>
              {done.map((c) => (
                <option key={c.capture_id} value={c.capture_id}>{when(c.finished_at)}: {t(`outcome.${c.outcome}`)}</option>
              ))}
            </select>
          </p>
        )}
        {shown !== null && <OneVisit key={shown} id={shown} onSessionEnded={onSessionEnded} />}
      </Loading>
    </section>
  )
}

function OneVisit({ id, onSessionEnded }: { id: number; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => getCapture(id), [id]), onSessionEnded)
  const c: Capture | null = state.data
  return (
    <Loading state={state}>
      {c && (
        <div className="visit">
          {c.screenshot_sha256
            ? (
              <figure className="box shot">
                <img src={`/api/v1/blobs/${c.screenshot_sha256}`} alt={t('case.visit.shot_alt', { url: c.final_url ?? c.input_url })} />
                <figcaption className="small mono wrap">SHA-256 {c.screenshot_sha256}</figcaption>
              </figure>
            )
            : <p className="box body pad">{t('case.visit.no_shot')}</p>}
          <dl className="box facts">
            <div><dt>{t('case.visit.outcome')}</dt><dd><b>{t(`outcome.${c.outcome}`)}</b>{c.detail && <div className="small wrap">{c.detail}</div>}</dd></div>
            <div><dt>{t('case.visit.asked')}</dt><dd className="mono wrap">{c.input_url}</dd></div>
            <div><dt>{t('case.visit.final')}</dt><dd className="mono wrap">{c.final_url ?? '–'}</dd></div>
            <div><dt>{t('case.visit.time')}</dt><dd>{when(c.finished_at)}</dd></div>
            <div><dt>{t('case.visit.page_title')}</dt><dd className="wrap">{c.page_title ?? '–'}</dd></div>
            <div><dt>{t('case.visit.http')}</dt><dd>{c.http_status ?? '–'}</dd></div>
            <div><dt>{t('case.visit.hops')}</dt>
              <dd>{c.hops.length === 0 ? '–' : <ol className="vals">{c.hops.map((h) => (
                <li key={h.no} className="mono wrap">{h.status ?? '–'} {h.url}{h.ip && ` (${h.ip})`}</li>))}</ol>}</dd></div>
            <div><dt>{t('case.visit.blocked')}</dt><dd>{c.blocked_requests.length === 0 ? t('case.visit.blocked_none')
              : <ul className="vals">{c.blocked_requests.slice(0, 20).map((b, i) => <li key={i} className="mono wrap">{b.method} {b.url}</li>)}</ul>}</dd></div>
            <div><dt>{t('case.visit.files')}</dt>
              <dd><ul className="vals">{c.files.map((f) => (
                <li key={f.sha256 + f.kind}><a href={`/api/v1/blobs/${f.sha256}`} target="_blank" rel="noreferrer">{f.kind.replace(/_/g, ' ')}</a>{' '}
                  <span className="small">{f.size.toLocaleString('en-US')} B</span></li>))}</ul></dd></div>
          </dl>
        </div>
      )}
    </Loading>
  )
}

// ---------------------------------------------------------------- domain (F10 lookups, F08 correlation)

/** `bare` leaves out the blacklist, watch and investigator boxes (the website profile shows them in their own places). */
export function Domain({ site, me, onSessionEnded, bare = false }: { site: number; me: Me; onSessionEnded: () => void; bare?: boolean }) {
  const { t } = useTranslation()
  const intel = useLoad<Intel>(useCallback(() => getIntel(site), [site]), onSessionEnded)
  const corr = useLoad<Correlation>(useCallback(() => getCorrelation(site), [site]), onSessionEnded)
  return (
    <section>
      {!bare && (
        <>
          <BlacklistBox site={site} onSessionEnded={onSessionEnded} />
          <WatchBox site={site} me={me} onSessionEnded={onSessionEnded} />
          <InvestigatorBox site={site} me={me} onSessionEnded={onSessionEnded} />
        </>
      )}
      <Ask ask={() => askIntel(site)} name={t('case.domain.again')} me={me} onAsked={() => void intel.reload()} onSessionEnded={onSessionEnded} />
      {corr.data && corr.data.lookalikes.length > 0 && (
        <div className="box list">
          <table aria-label={t('case.domain.looks')}>
            <thead><tr><th scope="col">{t('case.domain.looks')}</th><th scope="col">{t('case.domain.method')}</th><th scope="col">{t('case.domain.likeness')}</th>
              {corr.data.lookalikes.some((l) => SPELLING.includes(l.method)) && <th scope="col">{t('site.side_by_side')}</th>}</tr></thead>
            <tbody>{corr.data.lookalikes.map((l) => (
              <tr key={l.domain + l.method + l.direction}>
                <td className="mono wrap">{l.domain}{l.brand && <span className="small"> ({l.brand})</span>}</td>
                <td>{l.method.replace(/_/g, ' ')}</td><td>{l.score.toFixed(2)}</td>
                {corr.data!.lookalikes.some((x) => SPELLING.includes(x.method)) && (
                  <td>{SPELLING.includes(l.method)
                    ? <SideBySide a={intel.data?.domain ?? corr.data!.domain?.registrable ?? corr.data!.indicator?.value ?? ''} b={l.domain} />
                    : '–'}</td>
                )}
              </tr>))}</tbody>
          </table>
        </div>
      )}
      <Loading state={intel}>
        {intel.data && (
          <div className="box list">
            <table aria-label={t('case.tab.domain')}>
              <tbody>
                {intel.data.fields.map((f) => (
                  <tr key={f.field}>
                    <th scope="row">{f.field}</th>
                    <td>
                      {f.state === 'available' ? <Value v={f.value} /> : (
                        <>
                          <span className={`badge ${f.state === 'unknown' ? 'st-unknown' : 'st-pending'}`}>{t(`case.domain.${f.state}`)}</span>
                          {f.reason && <span className="small"> {f.reason}</span>}
                        </>
                      )}
                      {f.disagreement ? <div className="warn2">{t('case.domain.disagree')} <Value v={f.disagreement} /></div> : null}
                    </td>
                    <td className="small">{f.source ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Loading>
    </section>
  )
}

// ---------------------------------------------------------------- complaint (indicators, text on request)

function Complaint({ record, onSessionEnded }: { record: CaseRecord; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const rev = record.complaint.revision_id
  const state = useLoad(useCallback(() => getIndicators(rev), [rev]), onSessionEnded)
  const [text, setText] = useState<Narrative | 'failed' | null>(null)
  const rows: IndicatorRow[] = state.data?.indicators ?? []
  const show = async () => {
    const r = await readNarrative(rev)
    if (r.kind === 'signed_out') return onSessionEnded()
    setText(r.kind === 'ok' ? r.value : 'failed')
  }
  return (
    <section>
      {record.other_websites.length > 0 && (
        <p>{t('case.complaint.others')}{' '}
          {record.other_websites.map((o, i) => (
            <span key={o.id}>{i > 0 && ', '}<a className="mono" href={`/case/${o.id}`}>{o.value}</a></span>))}</p>
      )}
      <Loading state={state}>
        <div className="box list">
          {rows.length === 0 ? <p className="body pad">{t('case.complaint.none')}</p> : (
            <table aria-label={t('case.complaint.found')}>
              <thead><tr>
                <th scope="col">{t('case.complaint.type')}</th><th scope="col">{t('case.complaint.value')}</th>
                <th scope="col">{t('case.complaint.where')}</th><th scope="col">{t('case.complaint.role')}</th></tr></thead>
              <tbody>{rows.map((r, i) => (
                <tr key={i}>
                  <td>{t(`indicator.${r.type}`, { defaultValue: r.type })}</td>
                  <td className="mono wrap">{r.value}</td>
                  <td>{r.source_field === 'narrative' ? t('case.complaint.in_text') : r.source_field}</td>
                  <td>{t(`role_of.${r.role}`, { defaultValue: r.role })}
                    {r.role_source === 'model' && <div className="small">{t('case.complaint.by_ai')}</div>}</td>
                </tr>))}</tbody>
            </table>
          )}
        </div>
      </Loading>
      {text === null && <p><button type="button" className="plain" onClick={() => void show()}>{t('case.complaint.show')}</button>{' '}
        <span className="small">{t('intake.n.audit')}</span></p>}
      {text === 'failed' && <p className="err" role="alert">{t('intake.n.err')}</p>}
      {text !== null && text !== 'failed' && (
        <div className="box body pad narrtext">
          <p className="warn2">{t('intake.n.warning')}</p>
          {text.text === null ? <p>{t(text.cleared_at ? 'intake.n.cleared' : 'intake.n.none')}</p> : <div className="text">{text.text}</div>}
          <button type="button" className="plain" onClick={() => setText(null)}>{t('intake.n.close')}</button>
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------- the human decision (PS (l)) and its approval

const ACTIONS = ['accept', 'reject', 'modify', 'select_other_category', 'requires_further_examination',
  'mark_benign_false_positive', 'add_remark'] as const
type Action = (typeof ACTIONS)[number]
const NEEDS_AI: Action[] = ['accept', 'reject', 'modify']
const TYPED: Action[] = ['modify', 'select_other_category']

const MAX_FILES = 20 // the server takes at most 20 evidence files on one decision
const MAX_FILE_BYTES = 20 * 1024 * 1024 // the server's evidence file limit (EVIDENCE_MAX_BYTES)

export function DecisionForm({ record, next, onNext, onDone, onSessionEnded, send }: {
  /** Where the decision goes; without it, to this one record. */
  send?: (body: Record<string, unknown>) => Promise<Call<unknown>>
  record: CaseRecord
  /** The next case in the officer's list, for "Save and open next". */
  next: Neighbour | null
  onNext: (to: Neighbour) => void
  onDone: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const simple = send !== undefined // on the complaint page: each choice explained, files folded away, no key hints
  const queryClient = useQueryClient()
  const [types, setTypes] = useState<WebsiteType[]>([])
  const [frauds, setFrauds] = useState<FraudTypes | null>(null)
  const [action, setAction] = useState<Action | 'record_evidence' | ''>('')
  const [type, setType] = useState('')
  const [fraud, setFraud] = useState('')
  const [remarks, setRemarks] = useState('')
  const [files, setFiles] = useState<EvidenceFile[]>([])
  const [uploading, setUploading] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    void getWebsiteTypes().then((r) => r.kind === 'ok' && setTypes(r.value.website_types))
    void getFraudTypes().then((r) => r.kind === 'ok' && setFrauds(r.value))
  }, [])
  const offered = ACTIONS.filter((a) => record.proposal || !NEEDS_AI.includes(a))
  const offeredKey = offered.join(',')
  const typed = action !== '' && action !== 'record_evidence' && TYPED.includes(action)

  const save = async (andNext: boolean) => {
    if (busy || uploading > 0) return
    if (!action) return setError(t('case.d.choose'))
    if (typed && !type) return setError(t('refused.website_type_required'))
    if (action === 'add_remark' && !remarks.trim()) return setError(t('refused.remarks_required'))
    if (action === 'record_evidence' && files.length === 0) return setError(t('refused.evidence_required'))
    setBusy(true)
    setError(null)
    const r = await (send ?? ((body) => decide(record.id, body)))({
      action, ...(typed ? { website_type: type, ...(fraud ? { fraud_type: fraud } : {}) } : {}),
      ...(remarks.trim() ? { remarks: remarks.trim() } : {}),
      ...(files.length ? { evidence: files.map((f) => f.sha256) } : {}),
    })
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    void queryClient.invalidateQueries({ queryKey: ['queue'] }) // the case may have moved to another list
    if (andNext && next !== null) return onNext(next)
    onDone()
  }
  // The latest `save` for the key handler below, without adding and removing the handler on every key press.
  const saveRef = useRef(save)
  saveRef.current = save

  // 1 to 7 pick an action (in the order of the design, whether or not each one is offered); Ctrl+Enter saves and opens
  // the next case. Digits never fire while typing in a field; Ctrl+Enter also works from the remarks box.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void saveRef.current(true); return }
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return
      const n = Number(e.key)
      if (!Number.isInteger(n) || n < 1 || n > ACTIONS.length) return
      const a = ACTIONS[n - 1]
      if (!offeredKey.split(',').includes(a)) return
      e.preventDefault()
      setAction(a)
      setError(null)
      document.getElementById(`d-action-${a}`)?.focus()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [offeredKey])

  const attach = async (e: ChangeEvent<HTMLInputElement>) => {
    const picked = [...(e.target.files ?? [])]
    e.target.value = ''
    setError(null)
    for (const file of picked) {
      if (files.length + 1 > MAX_FILES) return setError(t('case.d.too_many', { n: MAX_FILES }))
      if (file.size > MAX_FILE_BYTES) { setError(t('refused.file_too_large')); continue }
      setUploading((n) => n + 1)
      const r = await uploadEvidence(file)
      setUploading((n) => n - 1)
      if (r.kind === 'signed_out') return onSessionEnded()
      if (r.kind !== 'ok') { setError(`${file.name}: ${refusal(r)}`); continue }
      setFiles((old) => (old.some((f) => f.sha256 === r.value.sha256) ? old : [...old, r.value].slice(0, MAX_FILES)))
    }
  }

  const attachPart = (
    <div className="attach">
      <label htmlFor="d-files">{t('case.d.attach')}</label>
      <input id="d-files" type="file" multiple accept=".png,.jpg,.jpeg,.pdf,image/png,image/jpeg,application/pdf"
        onChange={(e) => void attach(e)} />
      <p className="small">{t('case.d.attach_note')}</p>
      {uploading > 0 && <p className="small" role="status">{t('case.d.uploading')}</p>}
      {files.length > 0 && (
        <ul className="vals" aria-label={t('case.d.attached')}>
          {files.map((f) => (
            <li key={f.sha256}>
              <span className="wrap">{f.name}</span>{' '}
              <span className="small">{f.mime.replace(/^.*\//, '').toUpperCase()} · {f.size.toLocaleString('en-US')} B · {t('case.d.stored')}</span>
              <Hash value={f.sha256} />
              <button type="button" className="linkish" aria-label={t('case.d.remove', { name: f.name })}
                onClick={() => setFiles((old) => old.filter((x) => x.sha256 !== f.sha256))}>{t('case.d.remove_short')}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )

  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(false) }} noValidate>
      <fieldset>
        <legend>{t('case.d.title')}</legend>
        {!simple && !record.proposal && <p className="small">{t('case.d.no_ai')}</p>}
        {offered.map((a) => (
          <label key={a} className="radio">
            <input id={`d-action-${a}`} type="radio" name="action" value={a} checked={action === a} onChange={() => { setAction(a); setError(null) }} />
            {simple ? <span><b>{t(`case.action.${a}`)}</b><span className="small">{t(`case.hint.${a}`)}</span></span>
              : <><kbd aria-hidden="true">{ACTIONS.indexOf(a) + 1}</kbd> {t(`case.action.${a}`)}</>}
          </label>
        ))}
        {files.length > 0 && (
          <label className="radio">
            <input id="d-action-record_evidence" type="radio" name="action" value="record_evidence" checked={action === 'record_evidence'}
              onChange={() => { setAction('record_evidence'); setError(null) }} />
            {t('case.d.evidence_only')}
          </label>
        )}
      </fieldset>
      {typed && (
        <>
          <label htmlFor="d-type">{t('case.d.type')}</label>
          <select id="d-type" className="field" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">{t('case.d.pick')}</option>
            {types.map((w) => <option key={w.code} value={w.code}>{label.type(w)}</option>)}
          </select>
          <label htmlFor="d-fraud">{t('case.d.fraud')}</label>
          <select id="d-fraud" className="field" value={fraud} onChange={(e) => setFraud(e.target.value)}>
            <option value="">{t('case.d.fraud_none')}</option>
            {frauds?.categories.map((c) => (
              <optgroup key={c.code} label={label.pick(c.label, c.label_ta)}>
                {frauds.fraud_types.filter((f) => f.category === c.code)
                  .map((f) => <option key={f.code} value={f.code}>{label.pick(f.label, f.label_ta)}</option>)}
              </optgroup>
            ))}
          </select>
          <p className="small">{t('case.d.fraud_note')}</p>
        </>
      )}
      <label htmlFor="d-remarks">{t(simple && action !== 'add_remark' ? 'case.d.remarks_optional' : 'case.d.remarks')}</label>
      <textarea id="d-remarks" className="field" rows={2} maxLength={2000} value={remarks} onChange={(e) => setRemarks(e.target.value)} />
      {simple ? <details className="fold" open={files.length > 0 || undefined}><summary>{t('case.d.attach_open')}</summary><div className="foldbody">{attachPart}</div></details> : attachPart}
      {error && <p className="err" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" className="act" aria-disabled={busy || uploading > 0}>{t('case.d.save')}</button>
        {next !== null && (
          <button type="button" className="plain" aria-disabled={busy || uploading > 0} onClick={() => void save(true)}>
            {t('case.d.save_next')}{!simple && <> <kbd>Ctrl+Enter</kbd></>}</button>
        )}
      </div>
    </form>
  )
}

export function Approval({ record, me, onDone, onSessionEnded, send: post }: { send?: (d: 'approved' | 'returned', remark?: string) => Promise<Call<unknown>>; record: CaseRecord; me: Me; onDone: () => void; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const queryClient = useQueryClient()
  const [remark, setRemark] = useState('')
  const [error, setError] = useState<string | null>(null)
  if (record.approval.state !== 'pending' || !FINAL.includes(record.state)) return null
  if (me.role !== 'reviewer') return <p className="small">{t('case.a.waits')}</p>
  // The server (and the database) refuse a Reviewer who decided here since the last approval; say so before they try.
  const last = record.approvals.filter((a) => a.decision === 'approved').at(-1)?.decision_id ?? 0
  if (record.decisions.some((d) => d.by === me.username && d.id > last && !KEEP.includes(d.action))) {
    return <p className="warn2">{t('refused.checker_made_a_decision')}</p>
  }
  const send = async (decision: 'approved' | 'returned') => {
    setError(null)
    if (decision === 'returned' && !remark.trim()) return setError(t('refused.remark_required'))
    const r = await (post ?? ((d, words) => approveRecord(record.id, d, words)))(decision, remark.trim() || undefined)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    void queryClient.invalidateQueries({ queryKey: ['queue'] })
    onDone()
  }
  return (
    <div className="approve">
      <b>{t('case.a.title')}</b>
      <label htmlFor="a-remark">{t('case.a.remark')}</label>
      <textarea id="a-remark" className="field" rows={2} maxLength={2000} value={remark} onChange={(e) => setRemark(e.target.value)} />
      {error && <p className="err" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="act" onClick={() => void send('approved')}>{t('case.a.approve')}</button>
        <button type="button" className="plain" onClick={() => void send('returned')}>{t('case.a.return')}</button>
      </div>
    </div>
  )
}

export function History({ record }: { record: CaseRecord }) {
  const { t } = useTranslation()
  type Line = { at: string; by: string; what: string; remark: string | null }
  const lines: Line[] = [
    ...record.decisions.map((d) => ({ at: d.at, by: d.by, what: t(`case.action.${d.action}`), remark: d.remarks })),
    ...record.approvals.map((a) => ({ at: a.at, by: a.by, what: t(`case.h.${a.decision}`), remark: a.remark })),
  ].sort((a, b) => b.at.localeCompare(a.at))
  return (
    <section className="box panel history">
      <h2>{t('case.h.title')}</h2>
      <div className="body">
        {lines.length === 0 && <p className="small">{t('case.h.none')}</p>}
        <ul>{lines.map((l, i) => (
          <li key={i}><b>{l.what}</b> <span className="small">{l.by}, {when(l.at)}</span>{l.remark && <div className="wrap">{l.remark}</div>}</li>))}</ul>
      </div>
    </section>
  )
}
