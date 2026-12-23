// F05 Intake screens, built from wireframe 02 (approved by the owner on 12 Dec 2026).
// The file list and column matching live on /intake; since Stage 4 (C56) a file opens on its own page /intake/{id}
// (BatchPage) and one file's rows are its "Rows and set aside" tab.
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import {
  getBatch, listBatches, listRows, ncrpFields, readNarrative, saveMapping, uploadBatch, ROWS_PER_PAGE,
  type Batch, type BatchRow, type Limits, type Narrative, type NcrpField, type Upload,
} from '../api'
import { Link, navigate } from '../app/router'
import { href } from '../app/routes'

export const POLL_MS = 5000
const OPEN_STATES = ['queued', 'processing']
const ACK = 'Acknowledgement_No'
const MIB = 1024 * 1024

type Msg = { tone: 'ok' | 'error'; key: string; params?: Record<string, string> } | null
type View = { kind: 'list' } | { kind: 'mapping'; id: number; file: File | null }

const num = (n: number) => n.toLocaleString('en-US')
const when = (iso: string) =>
  new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false })
const mb = (limits: Limits | null) => String(limits ? Math.floor(limits.max_bytes / MIB) : 50)

const KNOWN_REFUSALS = ['file_too_large', 'too_many_rows', 'file_type', 'encoding', 'empty', 'no_rows', 'header_duplicate',
  'header_blank', 'csv_malformed', 'unpacked_too_large', 'not_synthetic', 'forbidden', 'request_not_allowed']

function refusal(code: string, limits: Limits | null): Msg {
  if (!KNOWN_REFUSALS.includes(code)) return { tone: 'error', key: 'intake.refused_other', params: { code } }
  return { tone: 'error', key: `intake.refused.${code}`,
    params: { mb: mb(limits), rows: num(limits?.max_rows ?? 200000) } }
}

function Status({ b }: { b: Batch }) {
  const { t } = useTranslation()
  const [cls, text] = ((): [string, string] => {
    switch (b.state) {
      case 'processing':
        return ['st-pending', t('intake.st.processing', { done: num(b.row_count - (b.pending_count ?? 0)), total: num(b.row_count) })]
      case 'mapping_required':
        return ['st-pending', t(b.layout_known ? 'intake.st.layout_saved' : 'intake.st.mapping_required')]
      case 'queued':
      case 'received':
        return ['st-pending', t(`intake.st.${b.state}`)]
      case 'completed':
        return ['st-ok', t('intake.st.completed')]
      case 'completed_with_errors':
        return ['st-unknown', t('intake.st.completed_with_errors', { n: num(b.quarantined_count + b.error_count) })]
      case 'failed':
        return ['st-down', t('intake.st.failed', { n: String(b.attempts ?? 3) })]
      default:
        return ['st-unknown', String(b.state)]
    }
  })()
  return <span className={`badge ${cls}`}>{text}</span>
}

export default function IntakePage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const [view, setView] = useState<View>({ kind: 'list' })
  const [list, setList] = useState<{ batches: Batch[]; limits: Limits } | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [msg, setMsg] = useState<Msg>(null)
  const [highlight, setHighlight] = useState<number | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [inputKey, setInputKey] = useState(0)
  const [busy, setBusy] = useState(false)

  const loadList = useCallback(async () => {
    const r = await listBatches()
    if (r.kind === 'ok') {
      setList(r.value)
      setLoadFailed(false)
    } else if (r.kind === 'signed_out') onSessionEnded()
    else setLoadFailed(true)
  }, [onSessionEnded])

  useEffect(() => {
    if (view.kind === 'list') void loadList()
  }, [view.kind, loadList])

  // While a file is waiting or being saved, the list refreshes itself; it stops when none is.
  const anyOpen = !!list?.batches.some((b) => OPEN_STATES.includes(b.state))
  useEffect(() => {
    if (view.kind !== 'list' || !anyOpen) return
    const h = setInterval(() => void loadList(), POLL_MS)
    return () => clearInterval(h)
  }, [view.kind, anyOpen, loadList])

  const limits = list?.limits ?? null

  // One place that turns an upload answer into what the officer sees (also used after column matching).
  const afterUpload = useCallback((r: Upload, sent: File) => {
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind === 'unreachable') return setMsg({ tone: 'error', key: 'intake.unreachable' })
    if (r.kind === 'refused') return setMsg(refusal(r.code, limits))
    if (r.kind === 'mapping') {
      setMsg(null)
      return setView({ kind: 'mapping', id: r.batch.id, file: sent })
    }
    setHighlight(r.batch.id)
    setMsg(r.kind === 'queued'
      ? { tone: 'ok', key: 'intake.received', params: { rows: num(r.batch.row_count) } }
      : { tone: 'ok', key: 'intake.duplicate', params: { when: when(r.batch.uploaded_at) } })
    setFile(null)
    setInputKey((k) => k + 1)
    setView({ kind: 'list' })
    void loadList()
  }, [limits, loadList, onSessionEnded])

  const upload = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    if (!file) return setMsg({ tone: 'error', key: 'intake.choose_first' })
    if (limits && file.size > limits.max_bytes) return setMsg(refusal('file_too_large', limits))
    setBusy(true)
    setMsg(null)
    const r = await uploadBatch(file)
    setBusy(false)
    afterUpload(r, file)
  }

  if (view.kind === 'mapping') {
    return (
      <MappingView
        id={view.id}
        file={view.file}
        onSessionEnded={onSessionEnded}
        onBack={(m) => {
          setMsg(m)
          setView({ kind: 'list' })
        }}
        onUploaded={afterUpload}
      />
    )
  }

  return (
    <div className="intake">
      <p className="back"><Link to={href('complaints')}>{t('nav.intake')}</Link></p>
      <h1>{t('intake.title')}</h1>

      <form className="box up" onSubmit={(e) => void upload(e)} noValidate>
        <div className="grow">
          <label htmlFor="up-file">{t('intake.file_label')}</label>
          <input key={inputKey} id="up-file" type="file" accept=".csv,.xlsx"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        <button className="act" type="submit" aria-disabled={busy}>{t('intake.upload')}</button>
      </form>
      <p className="small" style={{ margin: '6px 0 0' }}>
        {t('intake.limits', { mb: mb(limits), rows: num(limits?.max_rows ?? 200000) })}
        {limits && !limits.real_data_allowed && <> {t('intake.synthetic_only')}</>}
      </p>
      {busy && <p className="small">{t('intake.sending')}</p>}
      {msg && (msg.tone === 'ok'
        ? <p className="done msg" role="status">{t(msg.key, msg.params ?? {})}</p>
        : <p className="err msg" role="alert">{t(msg.key, msg.params ?? {})}</p>)}

      {loadFailed && <p className="err" role="alert">{t('intake.load_failed')}</p>}
      <section className="box panel list" aria-labelledby="recent-title">
        <h2 id="recent-title">{t('intake.recent')}</h2>
        {list && list.batches.length === 0 && <p className="body">{t('intake.empty')}</p>}
        {list && list.batches.length > 0 && (
          <table aria-labelledby="recent-title">
            <thead>
              <tr>
                <th scope="col">{t('intake.col_file')}</th>
                <th scope="col" className="num">{t('intake.col_rows')}</th>
                <th scope="col" className="num">{t('intake.col_saved')}</th>
                <th scope="col" className="num">{t('intake.col_aside')}</th>
                <th scope="col">{t('intake.col_status')}</th>
                <th scope="col"><span className="sr-only">{t('intake.col_actions')}</span></th>
              </tr>
            </thead>
            <tbody>
              {list.batches.map((b) => {
                const final = b.state === 'completed' || b.state === 'completed_with_errors'
                return (
                  <tr key={b.id} className={b.id === highlight ? 'sel' : undefined}>
                    <td>
                      <span className="mono">{b.file_name}</span>
                      <div className="small">{b.uploaded_by} · {when(b.uploaded_at)}</div>
                    </td>
                    <td className="num">{b.state === 'mapping_required' ? '–' : num(b.row_count)}</td>
                    <td className="num">{final ? num(b.ok_count) : '–'}</td>
                    <td className="num">{final ? num(b.quarantined_count) : '–'}</td>
                    <td><Status b={b} /></td>
                    <td className="nw">
                      {b.state === 'mapping_required' && b.layout_known ? null : b.state === 'mapping_required'
                        ? <button type="button" className="linkish"
                            onClick={() => setView({ kind: 'mapping', id: b.id, file: null })}>{t('intake.match')}</button>
                        : <button type="button" className="linkish"
                            onClick={() => navigate(href('intake_batch', { id: b.id }))}>{t('intake.open')}</button>}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}

// ---------------------------------------------------------------- Match the columns

function MappingView({ id, file, onSessionEnded, onBack, onUploaded }: {
  id: number
  file: File | null
  onSessionEnded: () => void
  onBack: (m: Msg) => void
  onUploaded: (r: Upload, sent: File) => void
}) {
  const { t } = useTranslation()
  const [batch, setBatch] = useState<Batch | null>(null)
  const [fields, setFields] = useState<{ notice: string; fields: NcrpField[] } | null>(null)
  const [failed, setFailed] = useState(false)
  const [choice, setChoice] = useState<Record<string, string>>({})
  const [name, setName] = useState('')
  const [error, setError] = useState<Msg>(null)
  const [twice, setTwice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void Promise.all([getBatch(id), ncrpFields()]).then(([b, f]) => {
      if (b.kind === 'signed_out' || f.kind === 'signed_out') return onSessionEnded()
      if (b.kind !== 'ok' || f.kind !== 'ok') return setFailed(true)
      setBatch(b.value)
      setFields(f.value)
      // A column whose name is a field's code or label (ignoring case and spaces) is chosen already.
      const key = (s: string) => s.trim().toLowerCase().replace(/[\s_]+/g, ' ')
      const pre: Record<string, string> = {}
      for (const h of b.value.header_list) {
        const hit = f.value.fields.find((x) => key(x.code) === key(h) || key(x.label) === key(h))
        pre[h] = hit ? hit.code : ''
      }
      setChoice(pre)
    })
  }, [id, onSessionEnded])

  const pii = new Set(fields?.fields.filter((f) => f.is_pii).map((f) => f.code))

  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || !batch) return
    const codes = Object.values(choice).filter(Boolean)
    const dup = codes.find((c, i) => codes.indexOf(c) !== i) ?? null
    setTwice(dup)
    if (!name.trim()) return setError({ tone: 'error', key: 'intake.map.need_name' })
    if (dup) return setError({ tone: 'error', key: 'intake.map.twice', params: { field: dup } })
    if (!codes.includes(ACK)) return setError({ tone: 'error', key: 'intake.map.need_ack', params: { field: ACK } })
    setBusy(true)
    const columns = Object.fromEntries(batch.header_list.map((h) => [h, choice[h] || null]))
    const r = await saveMapping(id, name.trim(), columns)
    const saved = r.kind === 'ok' || (r.kind === 'error' && r.detail === 'mapping_exists')
    if (r.kind === 'signed_out') return onSessionEnded()
    if (!saved) {
      setBusy(false)
      if (r.kind === 'error' && r.detail === 'mapping_name_taken') return setError({ tone: 'error', key: 'intake.map.name_taken' })
      if (r.kind === 'error' && r.detail === 'batch_not_waiting_for_mapping') {
        return onBack({ tone: 'error', key: 'intake.map.not_waiting' })
      }
      return setError({ tone: 'error', key: 'intake.map.err_save' })
    }
    if (!file) return onBack({ tone: 'ok', key: 'intake.map.saved_choose_again' })
    onUploaded(await uploadBatch(file), file) // THADAM did not keep the file: it is sent again from this page
  }

  return (
    <div className="intake">
      <div className="back">
        <button type="button" className="linkish" onClick={() => onBack(null)}>{t('intake.b.back')}</button>
      </div>
      <h1>{t('intake.map.title')}</h1>
      <p className="what">{t('intake.map.what')}</p>
      {failed && <p className="err" role="alert">{t('intake.map.err_load')}</p>}
      {batch && fields && (
        <form onSubmit={(e) => void save(e)} noValidate>
          <p className="next">{t('intake.map.file', { name: batch.file_name, n: String(batch.header_list.length) })}</p>
          <p className="warn2">{t('intake.map.place', { notice: fields.notice })}</p>
          {error && <p className="err" role="alert" style={{ marginBottom: 12 }}>{t(error.key, error.params ?? {})}</p>}
          <div className="box savebar">
            <div>
              <label htmlFor="map-name">{t('intake.map.name')}</label>
              <input id="map-name" className="field" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </div>
            <button className="act" type="submit" aria-disabled={busy}>{t('intake.map.save')}</button>
          </div>
          <div className="box map">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('intake.map.col_file')}</th>
                  <th scope="col">{t('intake.map.col_field')}</th>
                  <th scope="col"><span className="sr-only">{t('intake.map.col_note')}</span></th>
                </tr>
              </thead>
              <tbody>
                {batch.header_list.map((h, i) => {
                  const chosen = choice[h] ?? ''
                  const clash = !!twice && chosen === twice
                  return (
                    <tr key={h}>
                      <td><label htmlFor={`map-${i}`}>{h}</label></td>
                      <td>
                        <select id={`map-${i}`} className="field" value={chosen} aria-invalid={clash || undefined}
                          aria-describedby={clash ? `map-${i}-bad` : undefined}
                          onChange={(e) => {
                            setChoice({ ...choice, [h]: e.target.value })
                            setError(null)
                            setTwice(null)
                          }}>
                          <option value="">{t('intake.map.ignore')}</option>
                          {fields.fields.map((f) => <option key={f.code} value={f.code}>{f.code}</option>)}
                        </select>
                      </td>
                      <td className="small">
                        {clash && <span id={`map-${i}-bad`} className="bad">{t('intake.map.twice_here')}</span>}
                        {!clash && pii.has(chosen) && t('intake.map.pii')}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="small" style={{ margin: '8px 0 0' }}>{t(file ? 'intake.map.keep' : 'intake.map.keep_nofile')}</p>
        </form>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- One file: rows and complaint text

const REASONS: [RegExp, string][] = [
  [/^Cell in column (.+) starts like a spreadsheet formula$/, 'formula'],
  [/^Cell in column (.+) is longer than (\d+) characters$/, 'long'],
  [/^(.+) has characters that are not allowed$/, 'bad_chars'],
  [/^(.+) is missing$/, 'missing'],
]

/** The server stores the reason in English; known sentences are shown in the officer's language. */
function useReason() {
  const { t } = useTranslation()
  return (text: string) => {
    for (const [re, key] of REASONS) {
      const m = re.exec(text)
      if (m) return t(`intake.reason.${key}`, { col: m[1], n: m[2] ?? '' })
    }
    return text
  }
}

type Tab = 'all' | 'quarantined' | 'error'
const RED_ORDER = ['COMPLAINANT_MOBILE', 'COMPLAINANT_EMAIL', 'COMPLAINANT_NAME']
const TOKEN = /(\[COMPLAINANT_(?:NAME|MOBILE|EMAIL)\])/

/** The rows of one file. Since Stage 4 it is the "Rows and set aside" tab of the file's page (BatchPage), which
 *  shows the file's name and the way back itself (`embedded`). */
export function BatchView({ id, onBack, onSessionEnded, embedded = false }: {
  id: number; onBack: () => void; onSessionEnded: () => void; embedded?: boolean
}) {
  const { t } = useTranslation()
  const reason = useReason()
  const [batch, setBatch] = useState<Batch | null>(null)
  const [failed, setFailed] = useState(false)
  const [tab, setTab] = useState<Tab>('all')
  const [offset, setOffset] = useState(0)
  const [rows, setRows] = useState<BatchRow[] | null>(null)
  const [narr, setNarr] = useState<{ rev: number; ack: string; data: Narrative | null; failed: boolean } | null>(null)
  const links = useRef(new Map<number, HTMLButtonElement>())
  const heading = useRef<HTMLHeadingElement>(null)

  const loadBatch = useCallback(async () => {
    const r = await getBatch(id)
    if (r.kind === 'ok') setBatch(r.value)
    else if (r.kind === 'signed_out') onSessionEnded()
    else setFailed(true)
  }, [id, onSessionEnded])

  const isOpen = !!batch && OPEN_STATES.includes(batch.state)

  useEffect(() => { void loadBatch() }, [loadBatch])

  useEffect(() => {
    if (!isOpen) return
    const h = setInterval(() => void loadBatch(), POLL_MS)
    return () => clearInterval(h)
  }, [isOpen, loadBatch])

  useEffect(() => {
    void listRows(id, tab === 'all' ? null : tab, offset).then((r) => {
      if (r.kind === 'ok') setRows(r.value.rows)
      else if (r.kind === 'signed_out') onSessionEnded()
      else setFailed(true)
    })
  }, [id, tab, offset, isOpen, onSessionEnded])

  useEffect(() => {
    if (narr?.data || narr?.failed) heading.current?.focus({ preventScroll: true })
  }, [narr])

  const show = async (row: BatchRow) => {
    if (row.complaint_revision_id === null) return
    const rev = row.complaint_revision_id
    setNarr({ rev, ack: row.ack_no ?? '', data: null, failed: false })
    const r = await readNarrative(rev)
    if (r.kind === 'signed_out') return onSessionEnded()
    setNarr({ rev, ack: row.ack_no ?? '', data: r.kind === 'ok' ? r.value : null, failed: r.kind !== 'ok' })
  }

  const close = () => {
    const rev = narr?.rev
    setNarr(null) // the text is dropped from the page, not kept anywhere in the browser
    if (rev !== undefined) links.current.get(rev)?.focus()
  }

  const pick = (next: Tab) => {
    setTab(next)
    setOffset(0)
  }

  const sha = batch ? `${batch.file_sha256.slice(0, 8)}…${batch.file_sha256.slice(-5)}` : ''
  const badge: Record<BatchRow['state'], [string, string]> = {
    done: ['st-ok', 'intake.b.r_done'], quarantined: ['st-unknown', 'intake.b.r_q'],
    error: ['st-down', 'intake.b.r_err'], pending: ['st-pending', 'intake.b.r_pending'],
  }

  return (
    <div className="intake">
      {!embedded && (
        <div className="back">
          <button type="button" className="linkish" onClick={onBack}>{t('intake.b.back')}</button>
        </div>
      )}
      {failed && !batch && <p className="err" role="alert">{t('intake.b.err_load')}</p>}
      {batch && (
        <>
          {!embedded && <h1 className="mono" style={{ fontSize: 19 }}>{batch.file_name}</h1>}
          <p className="what small">{t('intake.b.meta', { when: when(batch.uploaded_at), by: batch.uploaded_by, sha })}</p>
          {batch.state === 'failed' && batch.last_error && (
            <p className="err" role="alert">{t('intake.b.stopped', { error: batch.last_error })}</p>
          )}
          <div className="box counts">
            <div><b>{num(batch.row_count)}</b>{t('intake.b.c_rows')}</div>
            <div><b>{num(batch.ok_count)}</b>{t('intake.b.c_saved')}</div>
            <div><b>{num(batch.quarantined_count)}</b>{t('intake.b.c_aside')}</div>
            <div><b>{num(batch.error_count)}</b>{t('intake.b.c_err')}</div>
            {batch.pending_count !== null && <div><b>{num(batch.pending_count)}</b>{t('intake.b.c_waiting')}</div>}
          </div>
          <div className={narr ? 'split' : 'split one'}>
            <div>
              <div className="tabs" role="group" aria-label={t('intake.b.rows_label')}>
                <button type="button" aria-pressed={tab === 'all'} onClick={() => pick('all')}>{t('intake.b.tab_all')}</button>
                <button type="button" aria-pressed={tab === 'quarantined'} onClick={() => pick('quarantined')}>
                  {t('intake.b.tab_aside', { n: num(batch.quarantined_count) })}
                </button>
                <button type="button" aria-pressed={tab === 'error'} onClick={() => pick('error')}>
                  {t('intake.b.tab_err', { n: num(batch.error_count) })}
                </button>
              </div>
              <div className="box list">
                <table aria-label={t('intake.b.rows_label')}>
                  <thead>
                    <tr>
                      <th scope="col" className="num">{t('intake.b.col_row')}</th>
                      <th scope="col">{t('intake.b.col_ack')}</th>
                      <th scope="col">{t('intake.b.col_mobile')}</th>
                      <th scope="col">{t('intake.b.col_status')}</th>
                      <th scope="col"><span className="sr-only">{t('intake.col_actions')}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows?.map((r) => (
                      <tr key={r.row_no} className={narr && r.complaint_revision_id === narr.rev ? 'sel' : undefined}>
                        <td className="num">{r.row_no}</td>
                        <td className="mono nw">{r.ack_no ?? '–'}</td>
                        <td className="mono nw">{r.complainant_mobile_mask ?? '–'}</td>
                        <td>
                          <span className={`badge ${badge[r.state][0]}`}>{t(badge[r.state][1])}</span>
                          {r.quarantine_reason && <div className="small">{reason(r.quarantine_reason)}</div>}
                          {r.error && <div className="small">{r.error}</div>}
                        </td>
                        <td className="nw">
                          {r.complaint_revision_id !== null && (
                            <button type="button" className="linkish" onClick={() => void show(r)}
                              ref={(el) => { if (el) links.current.set(r.complaint_revision_id as number, el) }}>
                              {t('intake.b.show')}
                            </button>
                          )}
                          {r.complaint_revision_id !== null && (
                            <> · <Link to={href('complaint', { id: r.complaint_revision_id }) + `?batch=${id}`}>{t('ci.open')}</Link></>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {rows && rows.length === 0 && <p className="body small" style={{ padding: '8px 10px' }}>{t('intake.b.none')}</p>}
              </div>
              {(offset > 0 || rows?.length === ROWS_PER_PAGE) && (
                <div className="pager">
                  {offset > 0 && <button type="button" className="plain"
                    onClick={() => setOffset(Math.max(0, offset - ROWS_PER_PAGE))}>{t('intake.b.prev')}</button>}
                  {rows?.length === ROWS_PER_PAGE && <button type="button" className="plain"
                    onClick={() => setOffset(offset + ROWS_PER_PAGE)}>{t('intake.b.next')}</button>}
                </div>
              )}
              <p className="small">{t('intake.b.aside_help')}</p>
            </div>
            {narr && (
              <section className="box panel narr" aria-labelledby="narr-title">
                <h2 id="narr-title" ref={heading} tabIndex={-1}>{t('intake.n.title', { ack: narr.ack })}</h2>
                <div className="body">
                  <p className="warn2">{t('intake.n.warning')}</p>
                  {!narr.data && !narr.failed && <p className="small">{t('intake.n.loading')}</p>}
                  {narr.failed && <p className="err" role="alert">{t('intake.n.err')}</p>}
                  {narr.data && (
                    <>
                      {narr.data.text === null
                        ? <p>{t(narr.data.cleared_at ? 'intake.n.cleared' : 'intake.n.none')}</p>
                        : (
                          // Complaint text is untrusted: it is shown as text only, never as HTML.
                          <div className="text">
                            {narr.data.text.split(TOKEN).map((part, i) =>
                              i % 2 === 1 ? <span key={i} className="tok">{part}</span> : part)}
                          </div>
                        )}
                      <div className="small">
                        {t('intake.n.meta', {
                          lang: t(`intake.lang.${narr.data.lang ?? 'unknown'}`, { defaultValue: t('intake.lang.unknown') }),
                          list: RED_ORDER.filter((k) => narr.data!.redactions[k])
                            .map((k) => t(`intake.n.red.${k}`, { n: String(narr.data!.redactions[k]) }))
                            .join(', ') || t('intake.n.replaced_none'),
                        })}
                      </div>
                      <div className="small" style={{ marginTop: 6 }}>{t('intake.n.audit')}</div>
                    </>
                  )}
                  <div className="actions" style={{ marginTop: 10 }}>
                    <button type="button" className="plain" onClick={close}>{t('intake.n.close')}</button>
                  </div>
                </div>
              </section>
            )}
          </div>
        </>
      )}
    </div>
  )
}
