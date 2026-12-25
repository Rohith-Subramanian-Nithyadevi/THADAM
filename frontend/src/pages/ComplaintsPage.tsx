// Complaints: every complaint of every file in one list, newest file first (redesign part 2, design document section 6).
// The filter, the file, the search and the page number live in the address, so Back returns to the same list.
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { listBatches, type Me } from '../api'
import { unwrap } from '../api/query'
import { Link, navigate, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { when } from '../components/CaseBits'
import { Badge, type Tone } from '../ui/Badge'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { PageHead } from '../ui/Info'
import { EmptyState, ErrorState, LoadingState } from '../ui/States'
import { COMPLAINTS_PAGE, getComplaints, SHOWS, type ComplaintRow, type Show } from '../worklist'
import { isOpen } from '../reports'
import AllReports from './AllReports'
import ReportBox from './ReportBox'
import s from './Complaints.module.css'

const n = (x: number) => x.toLocaleString('en-IN')
const TONE: Record<string, Tone> = { critical: 'bad', high: 'bad', medium: 'medium', low: 'ok' }
const MOST = 2
/** While a report is being made, this list alone is asked again: one question for every row and the batch. */
export const REPORT_POLL_MS = 2000

export default function ComplaintsPage({ me }: { me: Me }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const officer = me.role !== 'auditor'
  const asked = search.get('show') as Show | null
  const show: Show = asked && SHOWS.includes(asked) ? asked : 'all'
  const batch = /^[0-9]+$/.test(search.get('file') ?? '') ? search.get('file')! : ''
  const find = search.get('find') ?? ''
  const high = search.get('high') === '1'
  const offset = Math.max(0, Math.floor(Number(search.get('offset'))) || 0)
  const [typed, setTyped] = useState(find)
  const q = useQuery({
    queryKey: ['complaints', show, batch, find, high, offset],
    queryFn: () => unwrap(getComplaints({ show, batch, find, high, offset })),
    placeholderData: (prev) => prev,
    refetchInterval: ({ state: { data } }) => (data && (data.report_batch?.state === 'running' || data.complaints.some((c) => c.latest_report && isOpen(c.latest_report.state)))
      ? REPORT_POLL_MS : false),
    refetchIntervalInBackground: true,
  })
  const files = useQuery({ queryKey: ['files'], queryFn: () => unwrap(listBatches()), enabled: officer })
  const go = (values: Record<string, string | null>) => setSearch({ ...values, offset: null }, { push: true })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    go({ find: typed.trim() || null })
  }

  const columns: Column<ComplaintRow>[] = [
    {
      key: 'complaint', header: t('list.col.complaint'), width: '22%',
      cell: (c) => (
        <>
          <Link to={href('complaint', { id: c.revision_id })}>{c.ack_no}</Link>
          <div className="small">{t('list.place', { n: n(c.number), row: n(c.row_no) })}</div>
        </>
      ),
    },
    {
      key: 'about', header: t('list.col.about'), width: '17%',
      cell: (c) => (
        <>
          {c.sub_category ?? c.category ?? t('list.no_type')}
          {c.complaint_at && <div className="small">{when(c.complaint_at)}</div>}
        </>
      ),
    },
    {
      key: 'lost', header: t('list.col.lost'), width: '11%', align: 'end',
      cell: (c) => <span className="nw">{c.amount === null ? '–' : `₹${Number(c.amount).toLocaleString('en-IN')}`}</span>,
    },
    {
      key: 'website', header: t('list.col.website'), width: '19%',
      cell: (c) => (
        <div className={s.sites}>
          {c.websites.length === 0 && <span className="small">{t(c.status === 'reading' ? 'list.not_read' : 'list.none')}</span>}
          {c.websites.slice(0, MOST).map((w) => (
            <div key={w.site} className={s.site}>
              <span>{w.site}</span>
              <Badge tone={w.level ? TONE[w.level] : 'unknown'}>{t(w.level ? `dash.risk.${w.level}` : 'risk.not_enough')}</Badge>
            </div>
          ))}
          {c.websites.length > MOST && <span className="small">{t('list.more', { n: c.websites.length - MOST })}</span>}
        </div>
      ),
    },
    {
      key: 'status', header: t('list.col.status'), width: '12%',
      cell: (c) => <Badge tone={c.status === 'done' ? 'ok' : c.returned ? 'warn' : 'neutral'} family="review">
        {t(c.returned && c.status === 'to_decide' ? 'list.status.returned' : c.further && c.status === 'to_decide' ? 'list.status.further' : `list.status.${c.status}`)}
      </Badge>,
    },
    {
      key: 'report', header: t('list.col.report'), width: '19%', align: 'end',
      cell: (c) => <ReportBox revision={c.latest_revision_id} ack={c.ack_no} role={me.role} hasText={c.has_text} latest={c.latest_report} />,
    },
  ]

  return (
    <>
      <PageHead title={t('list.title')} info={[t('list.what'), t('list.order'), t('list.risk')]}>
        {officer && <button type="button" className="act" onClick={() => navigate(href('intake'))}>{t('list.upload')}</button>}
        {q.data && !q.isPlaceholderData && <AllReports filter={{ show, batch, find, high }} count={q.data.counts[show]} limit={q.data.report_limit} batch={q.data.report_batch} role={me.role} />}
      </PageHead>
      <form className="filters" role="search" aria-label={t('list.filters')} onSubmit={submit}>
        <div className="wide">
          <label htmlFor="cl-find">{t('list.find')}</label>
          <input id="cl-find" className="field" type="search" maxLength={200} value={typed} onChange={(e) => setTyped(e.target.value)} />
        </div>
        {officer && (
          <div className="wide">
            <label htmlFor="cl-file">{t('list.file')}</label>
            <select id="cl-file" className="field" value={batch} onChange={(e) => go({ file: e.target.value || null })}>
              <option value="">{t('list.every_file')}</option>
              {files.data?.batches.map((b) => <option key={b.id} value={b.id}>{b.file_name}</option>)}
            </select>
          </div>
        )}
        <button type="submit" className="act">{t('list.go')}</button>
        <label className={s.tick}><input type="checkbox" checked={high} onChange={(e) => go({ high: e.target.checked ? '1' : null })} /> {t('list.high')}</label>
      </form>
      <div className="tabs sub" role="group" aria-label={t('list.show')}>
        {SHOWS.map((k) => (
          <button key={k} type="button" aria-pressed={show === k} onClick={() => go({ show: k === 'all' ? null : k })}>
            {t(`list.f.${k}`)}{q.data ? ` (${n(q.data.counts[k])})` : ''}
          </button>
        ))}
      </div>
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {q.data && (
        <div className={s.listing}>
          <DataTable quiet caption={t('list.title')} columns={columns} rows={q.data.complaints} rowKey={(c) => String(c.id)} busy={q.isPlaceholderData}
            empty={show !== 'all' || find || batch || high ? <p className="box body pad">{t('list.empty_filter')}</p> : <EmptyState title={t('list.empty')} />} />
          <Pager offset={offset} limit={COMPLAINTS_PAGE} shown={q.data.complaints.length} total={q.data.counts[show]}
            onPage={(o) => setSearch({ offset: o ? String(o) : null }, { push: true })} />
        </div>
      )}
    </>
  )
}
