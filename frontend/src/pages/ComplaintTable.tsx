// The complaints of one Excel file, or of every file (`file` null), in one table: the same table in both places.
// The filter, the file, the search and the page number live in the address, so Back returns to the same list.
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { when } from '../components/CaseBits'
import { Badge, type Tone } from '../ui/Badge'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { Info } from '../ui/Info'
import { EmptyState, ErrorState, LoadingState } from '../ui/States'
import { COMPLAINTS_PAGE, getComplaints, getFiles, SHOWS, type ComplaintRow, type Show } from '../worklist'
import { isOpen } from '../reports'
import AllReports from './AllReports'
import ComplaintFilter, { InUse, narrowOf } from './ComplaintFilter'
import { day, FILES_POLL_MS, beingRead, FileName, stateOf, tableOf } from './FileTable'
import ReportBox from './ReportBox'
import SearchBox from './SearchBox'
import bar from './TopBar.module.css'
import s from './Complaints.module.css'

const n = (x: number) => x.toLocaleString('en-IN')
const TONE: Record<string, Tone> = { critical: 'bad', high: 'bad', medium: 'medium', low: 'ok' }
const RANK = ['critical', 'high', 'medium', 'low']
/** The highest risk first; "not enough data" comes last, and is never called safe. */
const worst = (sites: ComplaintRow['websites']) => [...sites].sort((a, b) => (RANK.indexOf(a.level ?? '') + 5) % 5 - (RANK.indexOf(b.level ?? '') + 5) % 5)
/** Daily files often differ only at the end (the date), so a long name loses its middle. The whole name is in the tooltip. */
export const shortName = (name: string) => (name.length > 30 ? `${name.slice(0, 11)}…${name.slice(-16)}` : name)
/** While a report is being made, this list alone is asked again: one question for every row and the batch. */
export const REPORT_POLL_MS = 2000
const COUNTED = ['list.status.to_decide', 'files.to_approve', 'files.finished']

export default function ComplaintTable({ me, file }: { me: Me; file: string | null }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const officer = me.role !== 'auditor'
  const asked = search.get('show') as Show | null
  const show: Show = asked && SHOWS.includes(asked) ? asked : 'all'
  const batch = file ?? ''
  const find = search.get('find') ?? ''
  const narrow = narrowOf(search)
  const offset = Math.max(0, Math.floor(Number(search.get('offset'))) || 0)
  const q = useQuery({
    queryKey: ['complaints', show, batch, find, narrow, offset],
    queryFn: () => unwrap(getComplaints({ show, batch, find, ...narrow, offset })),
    placeholderData: (prev) => prev,
    refetchInterval: ({ state: { data } }) => (data && (data.report_batch?.state === 'running' || data.complaints.some((c) => c.latest_report && isOpen(c.latest_report.state)))
      ? REPORT_POLL_MS : false),
    refetchIntervalInBackground: true,
  })
  const about = useQuery({
    queryKey: ['complaint-file', batch], queryFn: () => unwrap(getFiles({ batch })), enabled: file !== null,
    refetchInterval: ({ state: { data } }) => (data?.files.some(beingRead) ? FILES_POLL_MS : false),
  })
  const f = about.data?.files[0] ?? null
  const st = f && stateOf(f)
  // The file always stays in the address, so that clearing a filter never leaves the table.
  const go = (values: Record<string, string | null>) => setSearch({ file: file ?? 'all', ...values, offset: null }, { push: true })
  const all = file === null
  const columns: Column<ComplaintRow>[] = [
    {
      key: 'complaint', header: t('list.col.complaint'), width: all ? '18%' : '20%',
      cell: (c) => (
        <>
          <Link to={href('complaint', { id: c.revision_id })}>{c.ack_no}</Link>
          <div className="small">{t('list.place', { n: n(c.number), row: n(c.row_no) })}</div>
        </>
      ),
    },
    ...(all ? [{
      key: 'file', header: t('list.col.file'), width: '12%',
      cell: (c: ComplaintRow) => <Link to={tableOf(c.batch_id)} className={s.file} title={c.file_name} aria-label={c.file_name}><FileName name={shortName(c.file_name)} /></Link>,
    }] : []),
    {
      key: 'about', header: t('list.col.about'), width: all ? '15%' : '16%',
      cell: (c) => (
        <>
          {c.sub_category ?? c.category ?? t('list.no_type')}
          {c.complaint_at && <div className="small">{when(c.complaint_at)}</div>}
        </>
      ),
    },
    {
      key: 'lost', header: t('list.col.lost'), width: all ? '8%' : '10%', align: 'end',
      cell: (c) => <span className="nw">{c.amount === null ? '–' : `₹${Number(c.amount).toLocaleString('en-IN')}`}</span>,
    },
    {
      key: 'website', header: t('list.col.website'), width: all ? '22%' : '27%',
      cell: (c) => (
        <div className={s.sites}>
          {c.websites.length === 0 && <span className="small">{t(c.status === 'reading' ? 'list.not_read' : 'list.none')}</span>}
          {worst(c.websites).slice(0, 1).map((w) => (
            <div key={w.site} className={s.site}>
              <span>{w.site}</span>
              <Badge tone={w.level ? TONE[w.level] : 'unknown'}>{t(w.level ? `dash.risk.${w.level}` : 'risk.not_enough')}</Badge>
              {c.websites.length > 1 && <span className="small">{t('list.more', { n: c.websites.length - 1 })}</span>}
            </div>
          ))}
        </div>
      ),
    },
    {
      key: 'status', header: t('list.col.status'), width: all ? '10%' : '11%',
      cell: (c) => <Badge tone={c.status === 'done' ? 'ok' : c.returned ? 'warn' : 'neutral'} family="review">
        {t(c.returned && c.status === 'to_decide' ? 'list.status.returned' : c.further && c.status === 'to_decide' ? 'list.status.further' : `list.status.${c.status}`)}
      </Badge>,
    },
    {
      key: 'report', header: t('list.col.report'), width: all ? '15%' : '16%', align: 'end',
      cell: (c) => <ReportBox revision={c.latest_revision_id} ack={c.ack_no} role={me.role} hasText={c.has_text} latest={c.latest_report} />,
    },
  ]

  return (
    <>
      <div className={bar.line}>
        <p className={`back ${bar.back}`}><Link to={href('complaints')}>{t('files.back')}</Link></p>
        <h1>{all ? t('files.all') : f?.file_name ?? t('list.title')}</h1>
        <Info about={all ? t('files.all') : t('list.title')}>{f && <p>{t('files.uploaded', { day: day(f.uploaded_at) })}</p>}<p>{t('list.order')}</p><p>{t('list.risk')}</p></Info>
        {/* What the buttons below already count is not said twice. */}
        {f && st && !COUNTED.includes(st.key) && <Badge tone={st.tone}>{t(st.key)}</Badge>}
        {officer && f && (f.not_saved > 0
          ? <Link className={bar.link} to={`${href('intake_batch', { id: f.id })}?tab=rows`}>{t('files.not_saved', { count: f.not_saved, n: n(f.not_saved) })}</Link>
          : <Link className={bar.link} to={href('intake_batch', { id: f.id })}>{t('files.details')}</Link>)}
        <span className={bar.grow} />
        {q.data && !q.isPlaceholderData && <AllReports filter={{ show, batch, find, ...narrow }} count={q.data.counts[show]} limit={q.data.report_limit} batch={q.data.report_batch} role={me.role} />}
      </div>
      <div className={bar.line}>
        <div className="tabs sub" role="group" aria-label={t('list.show')}>
          {/* A choice that holds nothing is left out: fewer buttons to read. The one in use always stays. */}
          {SHOWS.filter((k) => k === 'all' || k === show || (q.data?.counts[k] ?? 0) > 0).map((k) => (
            <button key={k} type="button" aria-pressed={show === k} onClick={() => go({ show: k === 'all' ? null : k })}>
              {t(`list.f.${k}`)}{q.data ? ` (${n(q.data.counts[k])})` : ''}
            </button>
          ))}
        </div>
        <div className={bar.pair}>
        <SearchBox value={find} label={t('list.find')} onSearch={(x) => setSearch({ file: file ?? 'all', find: x, offset: null })} />
        <ComplaintFilter now={narrow} batch={batch} onChange={go} />
        </div>
      </div>
      <InUse now={narrow} onChange={go} />
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {q.data && (
        <div className={s.listing}>
          <DataTable quiet caption={t('list.title')} columns={columns} rows={q.data.complaints} rowKey={(c) => String(c.id)} busy={q.isPlaceholderData}
            empty={show !== 'all' || find || Object.values(narrow).some(Boolean) ? <p className="box body pad">{t('list.empty_filter')}</p> : <EmptyState title={t(all ? 'list.empty' : 'list.empty_file')} />} />
          {(offset > 0 || q.data.counts[show] > COMPLAINTS_PAGE) && <Pager offset={offset} limit={COMPLAINTS_PAGE} shown={q.data.complaints.length} total={q.data.counts[show]}
            onPage={(o) => setSearch({ offset: o ? String(o) : null }, { push: true })} />}
        </div>
      )}
    </>
  )
}
