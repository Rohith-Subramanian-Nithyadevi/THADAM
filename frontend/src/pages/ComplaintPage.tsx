// Stage 4 (DECISIONS C56, Stage 2 design W4): the Complaint Intelligence layer. What one complaint says, what THADAM
// found in it and how, and the officer's corrections.
// - Facts without personal data for every reader. Complaint text and suspect details only on request, for Analysts
//   and Reviewers, and every opening is audited by the server. Nothing of them is kept in the browser.
// - Each identifier says how it was found ("Text, rules" …), whose it is, and whether other complaints named it.
//   A role from the local model is marked AI. An officer's mark is shown with the officer's name.
// - The AI reading is asked for with a button, is marked as an AI suggestion and changes nothing by itself.
// - Complaint text is untrusted: shown as text only, never as HTML.
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { readNarrative, type Me, type Narrative } from '../api'
import { unwrap } from '../api/query'
import { Link, useLocation } from '../app/router'
import { href } from '../app/routes'
import { neighbours, pagesNeeded, type Neighbour } from '../app/neighbours'
import {
  ADDABLE, addIdentifier, askReading, COMPLAINTS_PAGE, getComplaints, getDetails, getIdentifiers, getReading, getSuspect, markIdentifier,
  ROLES, SHOWS, type Identifier, type IdRole, type Reading, type Show, type SuspectDetails,
} from '../complaints'
import { Badge } from '../ui/Badge'
import { Button } from '../ui/Button'
import { Fact, FactList } from '../ui/Fact'
import { Message } from '../ui/Message'
import { AiBlock, AiValue } from '../ui/Provenance'
import { ErrorState, LoadingState, QueryView, useErrorText } from '../ui/States'
import { POLL_MS } from './IntakePage'
import s from './Complaint.module.css'
import c from './Complaints.module.css'
import { WithInfo } from '../ui/Info'
import { Step } from './ComplaintStep'
import WebsiteSteps from './WebsiteDecision'

const n = (x: number) => x.toLocaleString('en-US')
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString('en-IN') : null)

export default function ComplaintPage({ id, me, onSessionEnded }: { id: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  const details = useQuery({ queryKey: ['complaint', id], queryFn: () => unwrap(getDetails(id)) })
  const ids = useQuery({ queryKey: ['identifiers', id], queryFn: () => unwrap(getIdentifiers(id)) })
  const [text, setText] = useState<Narrative | null>(null)
  const [focusId, setFocusId] = useState<number | null>(null)
  const d = details.data

  return (
    <div className={s.page}>
      <div role="navigation" aria-label={t('ci.crumbs')} className={s.crumbs}>
        <Link to={href('complaints')}>{t('nav.intake')}</Link><span aria-hidden="true"> › </span>
        {officer && d && <><Link to={href('intake_batch', { id: d.batch_id }) + '?tab=complaints'} className="mono">{d.file_name}</Link>
          <span aria-hidden="true"> › </span></>}
        <span aria-current="page">{t('ci.title')}</span>
      </div>
      {details.isError && <ErrorState error={details.error} onRetry={() => void details.refetch()} />}
      {details.isPending && <LoadingState lines={2} />}
      {d && (
        <header className={s.head}>
          <div>
            <h1 style={{ margin: 0 }}>{d.ack_no}</h1>
            <p className="small" style={{ margin: '4px 0 0' }}>
              {t('ci.head', { no: n(d.row_no - 1), row: n(d.row_no), file: d.file_name, n: d.revisions.findIndex((r) => r.revision_id === d.revision_id) + 1, of: d.revisions.length })}
              {d.is_synthetic && <> · <Badge tone="neutral">{t('ci.synthetic')}</Badge></>}
              {d.latest_revision_id !== d.revision_id && <> · <Badge tone="warn" family="status">{t('ci.older')}</Badge></>}
            </p>
          </div>
          {officer && <PrevNext id={id} batchId={d.batch_id} />}
        </header>
      )}

      <div className={c.trail}>
        <Step n={1} title={t('steps.happened')}>
          {d && (
            <section className={`box panel ${s.facts}`} aria-labelledby="ci-facts">
              <h2 id="ci-facts">{t('ci.facts.title')}</h2>
              <div className="body">
                <FactList>
                  <Fact label={t('ci.facts.category')} state={d.category ? 'available' : 'none'}
                    value={[d.category, d.sub_category, d.sub_sub_category].filter(Boolean).join(' › ')} />
                  <Fact label={t('ci.facts.when')} state={d.complaint_at ? 'available' : 'none'}
                    value={t('ci.facts.when_v', { complaint: when(d.complaint_at) ?? '–', incident: when(d.incident_at) ?? '–' })} />
                  <Fact label={t('ci.facts.place')} state={d.district || d.police_station ? 'available' : 'none'}
                    value={[d.police_station, d.district, d.state].filter(Boolean).join(', ')} />
                  <Fact label={t('ci.facts.amount')} state={d.amount || d.amount_raw ? 'available' : 'none'}
                    value={d.amount ? `₹ ${Number(d.amount).toLocaleString('en-IN')}` : d.amount_raw ?? ''} />
                  <Fact label={t('ci.facts.mobile')} state={d.complainant_mobile_mask ? 'available' : 'none'}
                    value={<span className="mono">{d.complainant_mobile_mask}</span>} />
                  <Fact label={t('ci.facts.status')} state={d.ncrp_status ? 'available' : 'none'} value={d.ncrp_status ?? ''} />
                  <Fact label={t('ci.facts.first')} state={d.first_seen ? 'available' : 'none'} value={when(d.first_seen) ?? ''} />
                </FactList>
              </div>
            </section>
          )}
          {officer && d && <TextPanel id={id} has={d.has_narrative} ids={ids.data?.identifiers ?? []} text={text}
            onText={setText} focusId={focusId} onPick={setFocusId} />}
          {officer && d && <SuspectPanel id={id} />}
          {officer && <ReadingBox id={id} />}
          {!officer && <Message tone="info">{t('ci.auditor')}</Message>}
        </Step>

        <Step n={2} title={t('steps.found')}>
          <section className="box panel" aria-labelledby="ci-ids">
            <h3 id="ci-ids" className="sr-only">{t('ci.ids.title')}</h3>
            <div className="body">
              <QueryView query={ids} lines={5} isEmpty={(x) => x.identifiers.length === 0}
                empty={<p>{t('ci.ids.none')}</p>}>
                {(x) => <IdentifierList id={id} items={x.identifiers} officer={officer} textOpen={!!text?.text}
                  focusId={focusId} onShow={setFocusId} />}
              </QueryView>
              {officer && d && <AddForm id={id} />}
            </div>
          </section>
        </Step>
        {d && <WebsiteSteps complaint={d.complaint_id} batch={d.batch_id} me={me} onSessionEnded={onSessionEnded} />}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- previous / next in the list it was opened from

function PrevNext({ id, batchId }: { id: number; batchId: number }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const from = Number(search.get('batch')) || batchId
  const show: Show = (SHOWS as readonly string[]).includes(search.get('show') ?? '') ? search.get('show') as Show : 'all'
  const find = search.get('find') ?? ''
  const offset = Math.max(0, Number(search.get('offset')) || 0)
  const page = (o: number, enabled = true) => ({
    queryKey: ['batch-complaints', from, show, find, o], queryFn: () => unwrap(getComplaints(from, show, find, o)), enabled,
  })
  const q = useQuery(page(offset))
  const ids = q.data?.complaints.map((r) => r.revision_id) ?? []
  const need = q.data ? pagesNeeded(id, ids, offset, COMPLAINTS_PAGE) : { before: false, after: false }
  const before = useQuery(page(Math.max(0, offset - COMPLAINTS_PAGE), need.before))
  const after = useQuery(page(offset + COMPLAINTS_PAGE, need.after))
  const revs = (x: typeof q, on: boolean) => (on ? x.data?.complaints.map((r) => r.revision_id) ?? [] : [])
  const place = neighbours(id, offset, COMPLAINTS_PAGE, revs(before, need.before), ids, revs(after, need.after))
  const link = (to: Neighbour) => {
    const keep = new URLSearchParams(search)
    if (to.offset) keep.set('offset', String(to.offset))
    else keep.delete('offset')
    return href('complaint', { id: to.id }) + (keep.toString() ? `?${keep}` : '')
  }
  if (!place) return null
  return (
    <div role="navigation" aria-label={t('ci.pn.label')} className={s.pn}>
      {place.prev ? <Link to={link(place.prev)}>{t('ci.pn.prev')}</Link> : <span className={s.off}>{t('ci.pn.prev')}</span>}
      <span className="small">{t('ci.pn.at', { n: n(place.position), of: n(q.data?.counts[show] ?? ids.length) })}</span>
      {place.next ? <Link to={link(place.next)}>{t('ci.pn.next')}</Link> : <span className={s.off}>{t('ci.pn.next')}</span>}
    </div>
  )
}

// ---------------------------------------------------------------- complaint text with highlights

function TextPanel({ id, has, ids, text, onText, focusId, onPick }: {
  id: number; has: boolean; ids: Identifier[]; text: Narrative | null; onText: (n: Narrative | null) => void
  focusId: number | null; onPick: (sid: number | null) => void
}) {
  const { t } = useTranslation()
  const errText = useErrorText()
  const open = useMutation({ mutationFn: () => unwrap(readNarrative(id)), onSuccess: onText })
  useEffect(() => () => onText(null), [id, onText]) // the text leaves the page with the complaint
  const marks = useMemo(() => ids.filter((x) => x.source_field === 'narrative' && x.span)
    .sort((a, b) => a.span![0] - b.span![0]), [ids])
  useEffect(() => {
    if (focusId === null) return
    document.getElementById(`ci-m-${focusId}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [focusId])

  const pieces = useMemo(() => {
    const body = text?.text
    if (!body) return null
    const out: ReactNode[] = []
    let at = 0
    for (const m of marks) {
      const [a, b] = m.span!
      if (a < at || b > body.length) continue // overlapping or outside: left as plain text
      out.push(body.slice(at, a))
      out.push(
        <mark key={m.sighting_id} id={`ci-m-${m.sighting_id}`} className={`${s.mark} ${s[`g_${group(m)}`] ?? ''}`}
          data-on={focusId === m.sighting_id || undefined} onClick={() => onPick(m.sighting_id)}
          title={t(`indicator.${m.type}`, { defaultValue: m.type })}>
          {body.slice(a, b)}
        </mark>)
      at = b
    }
    out.push(body.slice(at))
    return out
  }, [text, marks, focusId, onPick, t])

  return (
    <section className="box panel" aria-labelledby="ci-text">
      <h2 id="ci-text">{t('ci.text.title')}</h2>
      <div className="body">
        {!has && <p>{t('intake.n.none')}</p>}
        {has && !text && (
          <>
            <p className="small">{t('ci.text.ask')}</p>
            <Button kind="secondary" busy={open.isPending} onClick={() => open.mutate()}>{t('ci.text.show')}</Button>
            {open.isError && <Message tone="error">{errText(open.error)}</Message>}
          </>
        )}
        {text && (
          <>
            <p className="warn2">{t('intake.n.warning')}</p>
            {text.text === null
              ? <p>{t(text.cleared_at ? 'intake.n.cleared' : 'intake.n.none')}</p>
              : <div className={`text ${s.text}`}>{pieces}</div>}
            <p className="small">{t('ci.text.legend')}</p>
            <p className="small">{t('intake.n.audit')}</p>
            <Button kind="text" size="sm" onClick={() => { onText(null); onPick(null) }}>{t('intake.n.close')}</Button>
          </>
        )}
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- suspect details on request

function SuspectPanel({ id }: { id: number }) {
  const { t } = useTranslation()
  const errText = useErrorText()
  const [data, setData] = useState<SuspectDetails | null>(null)
  const open = useMutation({ mutationFn: () => unwrap(getSuspect(id)), onSuccess: setData })
  useEffect(() => () => setData(null), [id])
  const rows = (title: string, list: Record<string, string | number | null>[]) => list.length > 0 && (
    <div className={s.sub}>
      <h3>{title}</h3>
      {list.map((r, i) => (
        <p key={i} className="small mono">{Object.entries(r).filter(([k, v]) => k !== 'n' && v !== null && v !== '')
          .map(([k, v]) => `${t(`ci.sus.k.${k}`, { defaultValue: k })}: ${v}`).join(' · ')}</p>
      ))}
    </div>
  )
  return (
    <section className="box panel" aria-labelledby="ci-sus">
      <h2 id="ci-sus">{t('ci.sus.title')}</h2>
      <div className="body">
        {!data && (
          <>
            <p className="small">{t('ci.sus.ask')}</p>
            <Button kind="secondary" busy={open.isPending} onClick={() => open.mutate()}>{t('ci.sus.show')}</Button>
            {open.isError && <Message tone="error">{errText(open.error)}</Message>}
          </>
        )}
        {data && (
          <>
            <p className="warn2">{t('ci.sus.warning')}</p>
            <FactList>
              {data.fields.map((f) => (
                <Fact key={f.field} label={t(`ci.sus.f.${f.field}`, { defaultValue: f.field })}
                  state={f.value ? 'available' : 'none'} value={<span className="mono">{f.value}</span>} />
              ))}
            </FactList>
            {rows(t('ci.sus.suspects'), data.suspects)}
            {rows(t('ci.sus.platforms'), data.platforms)}
            {rows(t('ci.sus.payments'), data.payments)}
            {rows(t('ci.sus.crypto'), data.crypto)}
            <p className="small">{t('ci.sus.audit')}</p>
            <Button kind="text" size="sm" onClick={() => setData(null)}>{t('intake.n.close')}</Button>
          </>
        )}
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- identifiers

const WEB = ['url', 'domain']
const MONEY = ['upi_vpa', 'bank_account', 'ifsc', 'crypto_wallet', 'payment_link']
function group(x: Identifier): 'web' | 'money' | 'contact' | 'own' {
  const role = x.review?.action === 'role' ? x.review.role : x.role
  if (role === 'victim_own') return 'own'
  if (WEB.includes(x.type)) return 'web'
  if (MONEY.includes(x.type)) return 'money'
  return 'contact'
}

function method(x: Identifier): string {
  if (x.extractor === 'analyst') return 'officer'
  if (x.extractor === 'structured_field') return 'form'
  if (x.extractor === 'llm') return 'text_model'
  return x.source_field === 'narrative' ? 'text_rules' : 'form'
}

/** One row per identifier: the same value found in the text and in a form field is one identifier with two ways
 *  of being found. Roles are set per identifier (F07), so its sightings share one role. A mark goes to every sighting. */
interface Item { x: Identifier; sightings: number[]; methods: string[]; text: Identifier | null; review: Identifier['review'] }

function merge(items: Identifier[]): Item[] {
  const by = new Map<number, Item>()
  for (const x of items) {
    const it = by.get(x.indicator_id)
    const textOne = x.source_field === 'narrative' && x.span ? x : null
    if (!it) {
      by.set(x.indicator_id, { x, sightings: [x.sighting_id], methods: [method(x)], text: textOne, review: x.review })
      continue
    }
    it.sightings.push(x.sighting_id)
    if (!it.methods.includes(method(x))) it.methods.push(method(x))
    if (!it.text && textOne) it.text = textOne
    if (x.role_source === 'model' && it.x.role_source !== 'model') it.x = { ...it.x, role: x.role, role_source: x.role_source }
    if (x.review && (!it.review || x.review.at > it.review.at)) it.review = x.review
  }
  return [...by.values()]
}

function IdentifierList({ id, items, officer, textOpen, focusId, onShow }: {
  id: number; items: Identifier[]; officer: boolean; textOpen: boolean; focusId: number | null; onShow: (sid: number) => void
}) {
  const { t } = useTranslation()
  const merged = useMemo(() => merge(items), [items])
  const groups = (['web', 'money', 'contact', 'own'] as const)
    .map((g) => [g, merged.filter((it) => group({ ...it.x, review: it.review }) === g)] as const)
  return (
    <>
      {groups.filter(([, xs]) => xs.length > 0).map(([g, xs]) => (
        <div key={g} className={s.group}>
          <h3>{t(`ci.ids.g.${g}`)} <span className="small">({n(xs.length)})</span></h3>
          <ul className={s.ids}>
            {xs.map((it) => <IdentifierItem key={it.x.indicator_id} rev={id} it={it} officer={officer} textOpen={textOpen}
              on={focusId !== null && it.sightings.includes(focusId)} onShow={onShow} />)}
          </ul>
        </div>
      ))}
    </>
  )
}

function IdentifierItem({ rev, it, officer, textOpen, on, onShow }: {
  rev: number; it: Item; officer: boolean; textOpen: boolean; on: boolean; onShow: (sid: number) => void
}) {
  const { t } = useTranslation()
  const errText = useErrorText()
  const qc = useQueryClient()
  const x = it.x
  const [mode, setMode] = useState<'none' | 'reject' | 'role'>('none')
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [role, setRole] = useState<IdRole>(x.role)
  const item = useRef<HTMLLIElement>(null)
  useEffect(() => { if (on) item.current?.focus({ preventScroll: false }) }, [on])
  const mark = useMutation({
    mutationFn: async (body: { action: 'confirm' | 'reject' | 'role'; role?: IdRole; reason?: string }) => {
      for (const sid of it.sightings) await unwrap(markIdentifier(rev, { sighting_id: sid, ...body }))
    },
    onSuccess: () => {
      setMode('none')
      setReason('')
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: ['identifiers', rev] }),
  })
  const roleWord = t(`role_of.${x.role}`, { defaultValue: x.role })
  const r = it.review
  const shownRole = r?.action === 'role' && r.role ? r.role : null
  // A domain is shown as the domain; other kinds as THADAM wrote them down (the value it compares).
  const shown = x.type === 'domain' || x.type === 'url' ? x.value : (x.display || x.value)
  return (
    <li ref={item} tabIndex={-1} className={s.id} data-on={on || undefined} data-rejected={r?.action === 'reject' || undefined}>
      <div className={s.idRow}>
        <span className={s.kind}>{t(`indicator.${x.type}`, { defaultValue: x.type })}</span>
        <span className={s.value}>{shown}</span>
        <span>
          {x.role_source === 'model' ? <AiValue>{roleWord}</AiValue> : roleWord}
          {x.role_source === 'form' && <span className="small"> ({t('ci.ids.by_form')})</span>}
          {x.other_complaints > 0 && <span className={`small ${s.also}`}>{t('ci.ids.seen', { count: x.other_complaints })}</span>}
        </span>
        <button type="button" className="linkish" aria-expanded={open} aria-label={t(officer ? 'ci.ids.change_one' : 'ci.ids.more_one', { value: shown })}
          onClick={() => setOpen(!open)}>{t(open ? 'ci.ids.close' : officer ? 'ci.ids.change' : 'ci.ids.more')}</button>
      </div>
      {open && (
        <div className={s.idMeta}>
          <span className="small">{t('ci.ids.how')} {it.methods.map((m) => t(`ci.method.${m}`)).join(', ')}</span>
          {x.other_complaints === 0 && <span className="small">{t('ci.ids.first')}</span>}
          {textOpen && it.text && (
            <Button kind="text" size="sm" onClick={() => onShow(it.text!.sighting_id)}>{t('ci.ids.show_in_text')}</Button>
          )}
        </div>
      )}
      {r && (
        <p className={s.officer}>
          {r.action === 'confirm' && t('ci.mark.confirmed', { by: r.by ?? '?', when: when(r.at) })}
          {r.action === 'reject' && t('ci.mark.rejected', { by: r.by ?? '?', when: when(r.at), reason: r.reason ?? '' })}
          {r.action === 'role' && t('ci.mark.role', { by: r.by ?? '?', when: when(r.at), role: t(`role_of.${shownRole}`) })}
          {r.action === 'add' && t('ci.mark.added', { by: r.by ?? '?', when: when(r.at) }) + (r.reason ? ` ${r.reason}` : '')}
        </p>
      )}
      {officer && open && mode === 'none' && (
        <div className={s.acts}>
          <Button size="sm" kind="tonal" busy={mark.isPending} onClick={() => mark.mutate({ action: 'confirm' })}>{t('ci.mark.confirm')}</Button>
          <Button size="sm" onClick={() => setMode('reject')}>{t('ci.mark.reject')}</Button>
          <Button size="sm" kind="text" onClick={() => setMode('role')}>{t('ci.mark.change_role')}</Button>
        </div>
      )}
      {officer && open && mode === 'reject' && (
        <form className={s.inline} onSubmit={(e) => { e.preventDefault(); mark.mutate({ action: 'reject', reason }) }}>
          <label htmlFor={`rj-${x.indicator_id}`}>{t('ci.mark.reason')}</label>
          <input className="field" id={`rj-${x.indicator_id}`} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          <Button size="sm" type="submit" kind="primary" busy={mark.isPending}>{t('ci.mark.reject')}</Button>
          <Button size="sm" kind="text" onClick={() => setMode('none')}>{t('ci.cancel')}</Button>
        </form>
      )}
      {officer && open && mode === 'role' && (
        <form className={s.inline} onSubmit={(e) => { e.preventDefault(); mark.mutate({ action: 'role', role }) }}>
          <label htmlFor={`rl-${x.indicator_id}`}>{t('ci.mark.role_label')}</label>
          <select className="field" id={`rl-${x.indicator_id}`} value={role} onChange={(e) => setRole(e.target.value as IdRole)}>
            {ROLES.map((k) => <option key={k} value={k}>{t(`role_of.${k}`)}</option>)}
          </select>
          <Button size="sm" type="submit" kind="primary" busy={mark.isPending}>{t('ci.save')}</Button>
          <Button size="sm" kind="text" onClick={() => setMode('none')}>{t('ci.cancel')}</Button>
        </form>
      )}
      {mark.isError && <Message tone="error">{errText(mark.error)}</Message>}
    </li>
  )
}

function AddForm({ id }: { id: number }) {
  const { t } = useTranslation()
  const errText = useErrorText()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [type, setType] = useState<string>('url')
  const [value, setValue] = useState('')
  const [role, setRole] = useState<IdRole>('scam_site')
  const [reason, setReason] = useState('')
  const [done, setDone] = useState(false)
  const add = useMutation({
    mutationFn: () => unwrap(addIdentifier(id, { type, value, role, ...(reason.trim() ? { reason: reason.trim() } : {}) })),
    onSuccess: () => {
      setValue('')
      setReason('')
      setDone(true)
      setOpen(false)
      void qc.invalidateQueries({ queryKey: ['identifiers', id] })
      void qc.invalidateQueries({ queryKey: ['complaint', id] })
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (value.trim()) add.mutate()
  }
  if (!open) {
    return (
      <div className={s.addBar}>
        {done && <Message tone="success">{t('ci.add.done')}</Message>}
        <Button kind="secondary" onClick={() => { setOpen(true); setDone(false) }}>{t('ci.add.open')}</Button>
      </div>
    )
  }
  return (
    <form className={s.add} onSubmit={submit} aria-labelledby="ci-add">
      <WithInfo about={t('ci.add.title')} info={t('ci.add.help')}><h3 id="ci-add">{t('ci.add.title')}</h3></WithInfo>
      <label htmlFor="ci-add-type">{t('ci.add.type')}</label>
      <select className="field" id="ci-add-type" value={type} onChange={(e) => setType(e.target.value)}>
        {ADDABLE.map((k) => <option key={k} value={k}>{t(`indicator.${k}`, { defaultValue: k })}</option>)}
      </select>
      <label htmlFor="ci-add-value">{t('ci.add.value')}</label>
      <input id="ci-add-value" className="field mono" value={value} maxLength={2048} onChange={(e) => setValue(e.target.value)} />
      <label htmlFor="ci-add-role">{t('ci.mark.role_label')}</label>
      <select className="field" id="ci-add-role" value={role} onChange={(e) => setRole(e.target.value as IdRole)}>
        {ROLES.map((k) => <option key={k} value={k}>{t(`role_of.${k}`)}</option>)}
      </select>
      <label htmlFor="ci-add-reason">{t('ci.add.reason')}</label>
      <input className="field" id="ci-add-reason" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
      {add.isError && <Message tone="error">{errText(add.error)}</Message>}
      <div className={s.acts}>
        <Button type="submit" kind="primary" busy={add.isPending}>{t('ci.add.save')}</Button>
        <Button kind="text" onClick={() => setOpen(false)}>{t('ci.cancel')}</Button>
      </div>
    </form>
  )
}

// ---------------------------------------------------------------- the AI's reading

function ReadingBox({ id }: { id: number }) {
  const { t, i18n } = useTranslation()
  const errText = useErrorText()
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ['reading', id],
    queryFn: () => unwrap(getReading(id)),
    staleTime: 0,
    refetchInterval: (query) => (query.state.data?.requested ? POLL_MS : false),
  })
  const ask = useMutation({
    mutationFn: () => unwrap(askReading(id)),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['reading', id] }),
  })
  const askButton = (again: boolean) => (
    <Button kind={again ? 'text' : 'secondary'} size={again ? 'sm' : 'md'} busy={ask.isPending} onClick={() => ask.mutate()}>
      {t(again ? 'ci.ai.again' : 'ci.ai.ask')}
    </Button>
  )
  const body = (r: Reading) => (
    <>
      {r.summary ? <p>{r.summary}</p>
        : <p className="small">{r.checks.summary_dropped ? t('ci.ai.summary_dropped') : t('ci.ai.no_summary')}</p>}
      {r.points.length > 0 && (
        <>
          <p className="small"><b>{t('ci.ai.points')}</b></p>
          <ul className={s.points}>
            {r.points.map((p, i) => <li key={i}><span className="small">{t(`ci.ai.kind.${p.kind}`, { defaultValue: p.kind })}:</span> “{p.words}”</li>)}
          </ul>
        </>
      )}
      <p className="small"><b>{t('ai.fraud')}</b>{' '}
        {r.fraud_types.map((f, i) => (
          <span key={f.code}>{i > 0 && ', '}{i18n.language === 'ta' ? f.label_ta : f.label}
            {f.code !== 'category_undetermined' && ` (${t('ai.estimate', { pct: `${Math.round(Number(f.confidence) * 100)}%` })})`}</span>
        ))}
      </p>
      {r.abstained && <p className="small">{t(`ci.ai.why.${r.why_abstained}`, { defaultValue: t('ci.ai.why.other') })}</p>}
      {(r.checks.points_dropped ?? 0) > 0 && <p className="small">{t('ai.dropped', { n: r.checks.points_dropped })}</p>}
      {(r.checks.orders_removed ?? 0) > 0 && <p className="small">{t('ci.ai.orders', { n: r.checks.orders_removed })}</p>}
    </>
  )
  return (
    <AiBlock title={t('ci.ai.title')}
      meta={q.data?.reading ? t('ci.ai.meta', { model: q.data.reading.model, when: when(q.data.reading.created_at), version: q.data.reading.prompt_version }) : undefined}>
      <QueryView query={q} lines={3}>
        {(a) => (
          <>
            {a.reading ? body(a.reading) : !a.requested && <p className="small">{t('ci.ai.none')}</p>}
            {a.requested ? <p className="small" role="status">{t('ci.ai.waiting')}</p> : askButton(!!a.reading)}
            {ask.isError && <Message tone="error">{errText(ask.error)}</Message>}
            <p className="small">{t('ci.ai.advice')}</p>
          </>
        )}
      </QueryView>
    </AiBlock>
  )
}
