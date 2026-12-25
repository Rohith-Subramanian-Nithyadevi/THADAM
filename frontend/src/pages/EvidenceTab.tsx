// Case view, "Evidence and notice": sealed evidence bundles (F13) and draft Section 79(3)(b) notices (F14).
import { useCallback, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import {
  approveNotice, draftNotice, getBundle, getBundles, getNotices, makeBundle, prepareNotice, verifyBundle,
  type Bundle, type CaseRecord, type Checked, type NoticeRow, type Prepared, type PsItem,
} from '../cases'
import { useLabel, Value, when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import { WithInfo } from '../ui/Info'
import { TraceStep, TraceSteps } from '../ui/TraceSteps'

interface Props { record: CaseRecord; me: Me; onSessionEnded: () => void }

export default function EvidenceTab(props: Props) {
  return (
    <>
      <Bundles {...props} />
      <Notices {...props} />
    </>
  )
}

function Bundles({ record, me, onSessionEnded }: Props) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const list = useLoad(useCallback(() => getBundles(record.id), [record.id]), onSessionEnded)
  const [items, setItems] = useState<{ id: number; items: PsItem[] } | null>(null)
  const [checked, setChecked] = useState<({ id: number } & Checked) | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const make = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    const r = await makeBundle(record.id)
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setItems({ id: r.value.bundle.id, items: r.value.manifest.ps_items })
    void list.reload()
  }
  const open = async (b: Bundle) => {
    if (items?.id === b.id) return setItems(null)
    const r = await getBundle(b.id)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setItems({ id: b.id, items: r.value.manifest.ps_items })
  }
  const verify = async (b: Bundle) => {
    setError(null)
    const r = await verifyBundle(b.id)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setChecked({ id: b.id, ...r.value })
  }
  return (
    <section aria-labelledby="bundles-title">
      <WithInfo about={t('case.b.title')} info={t('case.b.what')}><h2 id="bundles-title" className="part">{t('case.b.title')}</h2></WithInfo>
      {me.role !== 'auditor' && <p><button type="button" className="plain" aria-disabled={busy} onClick={() => void make()}>{t('case.b.make')}</button></p>}
      {error && <p className="err" role="alert">{error}</p>}
      <Loading state={list}>
        {list.data?.bundles.length === 0 && <p className="box body pad">{t('case.b.none')}</p>}
        {list.data?.bundles.map((b) => (
          <div key={b.id} className="box body pad item">
            <b>{t('case.b.one', { id: b.id })}</b> <span className="small">{b.created_by}, {when(b.created_at)}</span>
            <div className="small mono wrap">SHA-256 {b.manifest_sha256}</div>
            <div className="rowacts">
              <button type="button" className="linkish" aria-expanded={items?.id === b.id} onClick={() => void open(b)}>{t('case.b.items')}</button>
              <button type="button" className="linkish" onClick={() => void verify(b)}>{t('case.b.verify')}</button>
              <a href={`/api/v1/evidence-bundles/${b.id}/download`} download>{t('case.b.download')}</a>
              <a href={`/api/v1/evidence-bundles/${b.id}/certificate.docx`} download>{t('case.b.certificate')}</a>
            </div>
            {checked?.id === b.id && (checked.valid
              ? <p className="done" role="status">{t('case.b.valid', { n: checked.files_checked })}</p>
              : (
                <div className="err" role="alert">{t('case.b.invalid')}
                  <ul className="vals">{checked.problems.map((p, i) => <li key={i}><span className="mono">{p.file}</span>: {p.problem}</li>)}</ul>
                </div>
              ))}
            {items?.id === b.id && (
              <table aria-label={t('case.b.items')}>
                <tbody>{items.items.map((i) => (
                  <tr key={i.no}>
                    <th scope="row">{i.no}. {i.name}</th>
                    <td>{i.status === 'available'
                      ? <>{i.value !== null && i.value !== undefined && <Value v={i.value} />}{i.files.length > 0 && <span className="small mono wrap"> {i.files.join(', ')}</span>}</>
                      : <><span className="badge st-unknown">{t('case.b.not_available')}</span> <span className="small">{i.reason}</span></>}</td>
                  </tr>))}</tbody>
              </table>
            )}
          </div>
        ))}
      </Loading>
    </section>
  )
}

const NOTICE_BADGE: Record<string, string> = {
  approved: 'st-ok', awaiting_approval: 'st-pending', preparing: 'st-pending', returned: 'lv-medium', failed: 'st-down',
}

type StepState = 'done' | 'now' | 'later' | 'blocked'

/** The six steps of a draft notice (Stage 2 design W9). Each says in words where the case stands; nothing here can
 * skip a step, because the server checks every one of them again. */
function NoticeSteps({ record, latest, writing }: { record: CaseRecord; latest: NoticeRow | null; writing: 'details' | 'check' | null }) {
  const { t } = useTranslation()
  const approved = record.approval.state === 'approved'
  const files = latest !== null && ['awaiting_approval', 'approved', 'returned'].includes(latest.state)
  const steps: { key: string; state: StepState; detail: string }[] = [
    { key: 'approved', state: approved ? 'done' : 'blocked',
      detail: approved ? t('case.o.s.approved_yes', { by: record.approval.by ?? '', when: when(record.approval.at) }) : t('case.o.s.approved_no') },
    { key: 'sealed', state: latest ? 'done' : approved ? 'later' : 'blocked', detail: t('case.o.s.sealed_how') },
    { key: 'details', state: latest ? 'done' : writing === 'details' ? 'now' : approved ? 'later' : 'blocked', detail: t('case.o.s.details_how') },
    { key: 'check', state: latest ? 'done' : writing === 'check' ? 'now' : approved ? 'later' : 'blocked', detail: t('case.o.s.check_how') },
    { key: 'third', state: latest?.state === 'approved' ? 'done' : latest?.state === 'awaiting_approval' ? 'now'
      : latest?.state === 'returned' ? 'blocked' : 'later', detail: t('case.o.s.third_how') },
    { key: 'files', state: files ? 'done' : latest?.state === 'preparing' ? 'now' : 'later',
      detail: files ? t('case.o.s.files_ready') : t('case.o.s.files_how') },
  ]
  return (
    <TraceSteps className="notesteps" aria-label={t('case.o.s.title')}>
      {steps.map((x, i) => (
        <TraceStep key={x.key} state={x.state === 'done' || x.state === 'now' ? x.state : 'wait'}>
          <b>{i + 1}. {t(`case.o.s.${x.key}`)}</b>{' '}
          <span className="small">({t(`case.o.s.state.${x.state}`)})</span>
          <div className="small">{x.detail}</div>
        </TraceStep>
      ))}
    </TraceSteps>
  )
}

function Notices({ record, me, onSessionEnded }: Props) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const list = useLoad(useCallback(() => getNotices(record.id), [record.id]), onSessionEnded)
  const [form, setForm] = useState<Prepared | null>(null)
  const [stage, setStage] = useState<'details' | 'check'>('details')
  const [error, setError] = useState<string | null>(null)
  const [remark, setRemark] = useState('')
  const start = async () => {
    setError(null)
    const r = await prepareNotice(record.id)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setStage('details')
    setForm(r.value)
  }
  const answer = async (n: NoticeRow, decision: 'approved' | 'returned') => {
    setError(null)
    if (decision === 'returned' && !remark.trim()) return setError(t('refused.remark_required'))
    const r = await approveNotice(n.id, decision, remark.trim() || undefined)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setRemark('')
    void list.reload()
  }
  const latest = list.data?.notices[0] ?? null
  return (
    <section aria-labelledby="notices-title">
      <WithInfo about={t('case.o.title')} info={t('case.o.what')}><h2 id="notices-title" className="part">{t('case.o.title')}</h2></WithInfo>
      {list.data && <NoticeSteps record={record} latest={latest} writing={form ? stage : null} />}
      {me.role !== 'auditor' && !form && (
        <p className="rowacts"><button type="button" className="plain" onClick={() => void start()}>{t('case.o.start')}</button>
          <button type="button" className="linkish" onClick={() => void list.reload()}>{t('case.refresh')}</button></p>
      )}
      {error && <p className="err" role="alert">{error}</p>}
      {form && (
        <NoticeForm record={record} prepared={form} stage={stage} onStage={setStage} onSessionEnded={onSessionEnded}
          onCancel={() => setForm(null)} onDone={() => { setForm(null); void list.reload() }} />
      )}
      <Loading state={list}>
        {list.data?.notices.length === 0 && !form && <p className="box body pad">{t('case.o.none')}</p>}
        {list.data?.notices.map((n) => (
          <div key={n.id} className="box body pad item">
            <b className="mono">{n.ref_no}</b>{' '}
            <span className={`badge ${NOTICE_BADGE[n.state] ?? 'st-unknown'}`}>{t(`case.o.state.${n.state}`, { defaultValue: n.state })}</span>{' '}
            <span className="small">{n.created_by}, {when(n.created_at)}</span>
            {!['preparing', 'failed'].includes(n.state) && (
              <div className="rowacts">
                <a href={`/api/v1/notices/${n.id}/docx`} download>{t('case.o.docx')}</a>
                <a href={`/api/v1/notices/${n.id}/pdf`} download>{t('case.o.pdf')}</a>
              </div>
            )}
            {n.state === 'awaiting_approval' && me.role !== 'reviewer' && <p className="small">{t('case.o.waits_third')}</p>}
            {me.role === 'reviewer' && n.state === 'awaiting_approval' && (
              <div>
                <p className="small">{t('case.o.third_rule')}</p>
                <label htmlFor={`n-remark-${n.id}`}>{t('case.a.remark')}</label>
                <input id={`n-remark-${n.id}`} className="field" maxLength={2000} value={remark} onChange={(e) => setRemark(e.target.value)} />
                <div className="actions">
                  <button type="button" className="act" onClick={() => void answer(n, 'approved')}>{t('case.o.approve')}</button>
                  <button type="button" className="plain" onClick={() => void answer(n, 'returned')}>{t('case.a.return')}</button>
                </div>
              </div>
            )}
          </div>
        ))}
      </Loading>
    </section>
  )
}

const FIELDS = ['addressee_name', 'addressee_email', 'officer_name', 'officer_rank', 'authorisation_order_no'] as const
type Fields = Record<(typeof FIELDS)[number], string>

function NoticeForm({ record, prepared, stage, onStage, onDone, onCancel, onSessionEnded }: {
  record: CaseRecord
  prepared: Prepared
  stage: 'details' | 'check'
  onStage: (s: 'details' | 'check') => void
  onDone: () => void
  onCancel: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const [v, setV] = useState<Fields>({ addressee_name: '', addressee_email: '', officer_name: '', officer_rank: '', authorisation_order_no: '' })
  const [date, setDate] = useState('')
  const [provisions, setProvisions] = useState(prepared.configured_provisions ?? '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Step 3: the details are checked here first, then step 4 shows what will go into the draft before it is written.
  const check = (e: FormEvent) => {
    e.preventDefault()
    const blank = FIELDS.find((f) => !v[f].trim())
    if (blank) return setError(t(`refused.${blank}_required`))
    if (!date) return setError(t('refused.authorisation_order_date_required'))
    if (!provisions.trim()) return setError(t('refused.provisions_required'))
    setError(null)
    onStage('check')
  }
  const send = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    const r = await draftNotice({ record_ids: [record.id], ...v, authorisation_order_date: date, provisions })
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    onDone()
  }
  if (stage === 'check') {
    const rows: [string, string][] = [
      [t('case.o.c.template'), `${prepared.template.code}${prepared.template.version ? ` v${prepared.template.version}` : ''} · ${t('case.o.c.placeholder')}`],
      [t('case.o.c.category'), prepared.category ? label.pick(prepared.category.label_ps, prepared.category.label_ta) : t('case.o.c.category_server')],
      [t('case.o.c.case'), `${record.complaint.ncrp_ack_no} · ${record.website.value}`],
      [t('case.o.f.addressee_name'), v.addressee_name.trim()],
      [t('case.o.f.addressee_email'), v.addressee_email.trim()],
      [t('case.o.f.officer_name'), `${v.officer_name.trim()}, ${v.officer_rank.trim()}`],
      [t('case.o.f.authorisation_order_no'), `${v.authorisation_order_no.trim()} · ${date}`],
      [t('case.o.f.provisions'), provisions.trim()],
      [t('case.o.c.evidence'), t('case.o.c.evidence_how')],
    ]
    return (
      <section className="box body pad nform" aria-labelledby="ncheck-title">
        <h3 id="ncheck-title">{t('case.o.c.title')}</h3>
        <p className="warn2">{t('case.o.placeholder')}</p>
        <dl className="facts">{rows.map(([k, x]) => <div key={k}><dt>{k}</dt><dd className="wrap">{x}</dd></div>)}</dl>
        <p className="small">{t('case.o.c.note')}</p>
        {error && <p className="err" role="alert">{error}</p>}
        <div className="actions">
          <button type="button" className="act" aria-disabled={busy} onClick={() => void send()}>{t('case.o.c.create')}</button>
          <button type="button" className="plain" onClick={() => onStage('details')}>{t('case.o.c.back')}</button>
          <button type="button" className="plain" onClick={onCancel}>{t('case.o.cancel')}</button>
        </div>
      </section>
    )
  }
  return (
    <form className="box body pad nform" onSubmit={check} noValidate>
      <p className="warn2">{t('case.o.placeholder')}</p>
      <p className="small">{t('case.o.subject', { subject: label.pick(prepared.template.subject_en, prepared.template.subject_ta) })}</p>
      {prepared.suggested_addressees.map((a) => (
        <p key={a.role + a.email} className="small">
          {t(`case.o.suggest.${a.role}`, { defaultValue: a.role })}: {a.name}, <span className="mono">{a.email}</span>{' '}
          <button type="button" className="linkish" onClick={() => setV({ ...v, addressee_name: a.name, addressee_email: a.email })}>{t('case.o.use')}</button>
        </p>
      ))}
      <div className="grid2">
        {FIELDS.map((f) => (
          <div key={f}>
            <label htmlFor={`nf-${f}`}>{t(`case.o.f.${f}`)}</label>
            <input id={`nf-${f}`} className="field" maxLength={300} value={v[f]} onChange={(e) => setV({ ...v, [f]: e.target.value })} />
          </div>
        ))}
        <div>
          <label htmlFor="nf-date">{t('case.o.f.date')}</label>
          <input id="nf-date" type="date" className="field" value={date} onChange={(e) => setDate(e.target.value)} />
        </div>
      </div>
      <label htmlFor="nf-prov">{t('case.o.f.provisions')}</label>
      <textarea id="nf-prov" className="field" rows={2} maxLength={2000} value={provisions} onChange={(e) => setProvisions(e.target.value)} />
      <p className="small">{t('case.o.prov_note')}</p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" className="act">{t('case.o.make')}</button>
        <button type="button" className="plain" onClick={onCancel}>{t('case.o.cancel')}</button>
      </div>
    </form>
  )
}
