// F15 Case view: one complaint x one website (wireframe 04). Score and reasons first, evidence one click away, and the
// human decision always on the right. The AI's suggestion and the score are advice; only people decide.
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { readNarrative, type Call, type Me, type Narrative } from '../api'
import {
  approveRecord, askCapture, askIntel, confirmFlag, decide, getCapture, getCaptures, getCorrelation,
  getFraudTypes, getIndicators, getIntel, getRecord, getScore, getWebsiteTypes, type Capture, type CaptureRow,
  type CaseRecord, type Correlation, type Flag, type FraudTypes, type IndicatorRow, type Intel, type Score,
  type WebsiteType,
} from '../cases'
import { LevelBadge, StatusBadge, useLabel, Value, when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import BlacklistBox from './BlacklistBox'
import EvidenceTab from './EvidenceTab'

const TABS = ['reasons', 'visit', 'domain', 'complaint', 'evidence'] as const
type Tab = (typeof TABS)[number]
const FINAL = ['confirmed', 'modified', 'rejected', 'benign_false_positive']
const KEEP = ['add_remark', 'record_evidence']

export default function CasePage({ id, me, onBack, onSessionEnded }: {
  id: number
  me: Me
  onBack: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const [tab, setTab] = useState<Tab>('reasons')
  const rec = useLoad(useCallback(() => getRecord(id), [id]), onSessionEnded)
  const record = rec.data?.record ?? null
  const site = record?.website.id ?? 0

  return (
    <div className="case">
      <div className="back"><button type="button" className="linkish" onClick={onBack}>{t('case.back')}</button></div>
      {!record && (rec.error?.status === 404
        ? <p className="err" role="alert">{t('case.not_found')}</p>
        : <Loading state={rec} />)}
      {record && (
        <div className="cols">
          <div className="left">
            <h1 className="mono site">{record.website.value}</h1>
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
                  {tab === 'reasons' && <Reasons score={score} me={me} onChanged={reloadScore} onSessionEnded={onSessionEnded} />}
                  {tab === 'visit' && <Visit site={site} me={me} onSessionEnded={onSessionEnded} />}
                  {tab === 'domain' && <Domain site={site} me={me} onSessionEnded={onSessionEnded} />}
                  {tab === 'complaint' && <Complaint record={record} onSessionEnded={onSessionEnded} />}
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
                {me.role !== 'auditor' && (
                  <>
                    <Approval record={record} me={me} onDone={() => void rec.reload()} onSessionEnded={onSessionEnded} />
                    <DecisionForm key={record.decisions.length} record={record} onDone={() => void rec.reload()}
                      onSessionEnded={onSessionEnded} />
                  </>
                )}
              </div>
            </section>
            <History record={record} />
          </aside>
        </div>
      )}
    </div>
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
        {state.data ? <LevelBadge score={score} /> : <Loading state={state} />}
        {score && (
          <>
            <div><b>{score.red_flag_pct === null ? '–' : score.pct_label}</b>{t('case.n.pct')}</div>
            <div><b>{score.red_flags}</b>{t('case.n.flags')}</div>
            <div><b>{t('case.n.of', { a: score.evaluated_criteria, b: score.applicable_criteria })}</b>{t('case.n.checked')}</div>
            <div><b>{score.coverage_pct === null ? '–' : `${score.coverage_pct}%`}</b>{t('case.n.coverage')}</div>
          </>
        )}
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

function Reasons({ score, me, onChanged, onSessionEnded }: {
  score: Score | null
  me: Me
  onChanged: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const [kind, setKind] = useState<Kind>('found')
  const [open, setOpen] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (!score) return <p className="box body pad">{t('case.no_score')}</p>
  const shown = score.flags.filter((f) => kindOf(f) === kind)
  const mark = async (f: Flag, state: 'confirmed' | 'rejected') => {
    setError(null)
    const r = await confirmFlag(f.id, state)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    onChanged()
  }
  return (
    <section>
      <div className="tabs sub" role="group" aria-label={t('case.kinds')}>
        {KINDS.map((k) => (
          <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>
            {t(`case.kind.${k}`)} ({score.flags.filter((f) => kindOf(f) === k).length})
          </button>
        ))}
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="box list">
        {shown.length === 0 && <p className="body pad">{t(`case.kind_empty.${kind}`)}</p>}
        {shown.length > 0 && (
          <table aria-label={t(`case.kind.${kind}`)}>
            <tbody>
              {shown.map((f) => (
                <tr key={f.rule_code}>
                  <td>
                    <b>{label.pick(f.title_en, f.title_ta)}</b>
                    <div>{label.pick(f.reason_en, f.reason_ta)}</div>
                    <div className="small">
                      {f.rule_code} · {t(`family.${f.family}`, { defaultValue: f.family })} · {t('case.weight', { n: f.weight })}
                      {f.ps_reference && ` · ${f.ps_reference}`}
                    </div>
                    {open === f.rule_code && <div className="ev"><Value v={f.evidence} /></div>}
                  </td>
                  <td className="flagacts">
                    {f.evidence !== null && (
                      <button type="button" className="linkish" aria-expanded={open === f.rule_code}
                        aria-label={t('case.evidence_of', { what: label.pick(f.title_en, f.title_ta) })}
                        onClick={() => setOpen(open === f.rule_code ? null : f.rule_code)}>{t('case.evidence')}</button>
                    )}
                    {f.applicable && f.result !== null && (
                      <div className="small">
                        {f.human
                          ? t(`case.human.${f.human.state}${f.human.current ? '' : '_old'}`, { by: f.human.by })
                          : t('case.human.pending')}
                      </div>
                    )}
                    {me.role !== 'auditor' && f.applicable && f.result !== null && (
                      <div className="nw">
                        {(['confirmed', 'rejected'] as const).map((s) => (
                          <button key={s} type="button" className="mini" aria-pressed={f.human?.current === true && f.human.state === s}
                            aria-label={t(`case.mark.${s}_one`, { what: label.pick(f.title_en, f.title_ta) })}
                            onClick={() => void mark(f, s)}>{t(`case.mark.${s}`)}</button>
                        ))}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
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

function Visit({ site, me, onSessionEnded }: { site: number; me: Me; onSessionEnded: () => void }) {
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

function Domain({ site, me, onSessionEnded }: { site: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const intel = useLoad<Intel>(useCallback(() => getIntel(site), [site]), onSessionEnded)
  const corr = useLoad<Correlation>(useCallback(() => getCorrelation(site), [site]), onSessionEnded)
  return (
    <section>
      <BlacklistBox site={site} onSessionEnded={onSessionEnded} />
      <Ask ask={() => askIntel(site)} name={t('case.domain.again')} me={me} onAsked={() => void intel.reload()} onSessionEnded={onSessionEnded} />
      {corr.data && corr.data.lookalikes.length > 0 && (
        <div className="box list">
          <table aria-label={t('case.domain.looks')}>
            <thead><tr><th scope="col">{t('case.domain.looks')}</th><th scope="col">{t('case.domain.method')}</th><th scope="col">{t('case.domain.likeness')}</th></tr></thead>
            <tbody>{corr.data.lookalikes.map((l) => (
              <tr key={l.domain + l.method + l.direction}>
                <td className="mono wrap">{l.domain}{l.brand && <span className="small"> ({l.brand})</span>}</td>
                <td>{l.method.replace(/_/g, ' ')}</td><td>{l.score.toFixed(2)}</td>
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

function DecisionForm({ record, onDone, onSessionEnded }: { record: CaseRecord; onDone: () => void; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const [types, setTypes] = useState<WebsiteType[]>([])
  const [frauds, setFrauds] = useState<FraudTypes | null>(null)
  const [action, setAction] = useState<Action | ''>('')
  const [type, setType] = useState('')
  const [fraud, setFraud] = useState('')
  const [remarks, setRemarks] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    void getWebsiteTypes().then((r) => r.kind === 'ok' && setTypes(r.value.website_types))
    void getFraudTypes().then((r) => r.kind === 'ok' && setFrauds(r.value))
  }, [])
  const offered = ACTIONS.filter((a) => record.proposal || !NEEDS_AI.includes(a))
  const typed = action !== '' && TYPED.includes(action)
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    if (!action) return setError(t('case.d.choose'))
    if (typed && !type) return setError(t('refused.website_type_required'))
    if (action === 'add_remark' && !remarks.trim()) return setError(t('refused.remarks_required'))
    setBusy(true)
    setError(null)
    const r = await decide(record.id, {
      action, ...(typed ? { website_type: type, ...(fraud ? { fraud_type: fraud } : {}) } : {}),
      ...(remarks.trim() ? { remarks: remarks.trim() } : {}),
    })
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    onDone()
  }
  return (
    <form onSubmit={(e) => void send(e)} noValidate>
      <fieldset>
        <legend>{t('case.d.title')}</legend>
        {!record.proposal && <p className="small">{t('case.d.no_ai')}</p>}
        {offered.map((a) => (
          <label key={a} className="radio">
            <input type="radio" name="action" value={a} checked={action === a} onChange={() => { setAction(a); setError(null) }} />
            {t(`case.action.${a}`)}
          </label>
        ))}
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
      <label htmlFor="d-remarks">{t('case.d.remarks')}</label>
      <textarea id="d-remarks" className="field" rows={2} maxLength={2000} value={remarks} onChange={(e) => setRemarks(e.target.value)} />
      {error && <p className="err" role="alert">{error}</p>}
      <div className="actions"><button type="submit" className="act" aria-disabled={busy}>{t('case.d.save')}</button></div>
    </form>
  )
}

function Approval({ record, me, onDone, onSessionEnded }: { record: CaseRecord; me: Me; onDone: () => void; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const refusal = useRefusal()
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
    const r = await approveRecord(record.id, decision, remark.trim() || undefined)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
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

function History({ record }: { record: CaseRecord }) {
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
