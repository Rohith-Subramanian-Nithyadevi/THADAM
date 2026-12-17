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
      <h2 id="bundles-title" className="part">{t('case.b.title')}</h2>
      <p className="small">{t('case.b.what')}</p>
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

function Notices({ record, me, onSessionEnded }: Props) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const list = useLoad(useCallback(() => getNotices(record.id), [record.id]), onSessionEnded)
  const [form, setForm] = useState<Prepared | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [remark, setRemark] = useState('')
  const start = async () => {
    setError(null)
    const r = await prepareNotice(record.id)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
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
  return (
    <section aria-labelledby="notices-title">
      <h2 id="notices-title" className="part">{t('case.o.title')}</h2>
      <p className="small">{t('case.o.what')}</p>
      {me.role !== 'auditor' && !form && (
        <p className="rowacts"><button type="button" className="plain" onClick={() => void start()}>{t('case.o.start')}</button>
          <button type="button" className="linkish" onClick={() => void list.reload()}>{t('case.refresh')}</button></p>
      )}
      {error && <p className="err" role="alert">{error}</p>}
      {form && (
        <NoticeForm record={record} prepared={form} onSessionEnded={onSessionEnded} onCancel={() => setForm(null)}
          onDone={() => { setForm(null); void list.reload() }} />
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
            {me.role === 'reviewer' && n.state === 'awaiting_approval' && (
              <div>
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

function NoticeForm({ record, prepared, onDone, onCancel, onSessionEnded }: {
  record: CaseRecord
  prepared: Prepared
  onDone: () => void
  onCancel: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const [v, setV] = useState({ addressee_name: '', addressee_email: '', officer_name: '', officer_rank: '', authorisation_order_no: '' })
  const [date, setDate] = useState('')
  const [provisions, setProvisions] = useState(prepared.configured_provisions ?? '')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    const blank = FIELDS.find((f) => !v[f].trim())
    if (blank) return setError(t(`refused.${blank}_required`))
    if (!date) return setError(t('refused.authorisation_order_date_required'))
    if (!provisions.trim()) return setError(t('refused.provisions_required'))
    setBusy(true)
    setError(null)
    const r = await draftNotice({ record_ids: [record.id], ...v, authorisation_order_date: date, provisions })
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    onDone()
  }
  return (
    <form className="box body pad nform" onSubmit={(e) => void send(e)} noValidate>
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
        <button type="submit" className="act" aria-disabled={busy}>{t('case.o.make')}</button>
        <button type="button" className="plain" onClick={onCancel}>{t('case.o.cancel')}</button>
      </div>
    </form>
  )
}
