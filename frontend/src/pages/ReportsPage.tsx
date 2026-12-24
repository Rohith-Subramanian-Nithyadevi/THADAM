// Stage 7 (Stage 2 design S16; DECISIONS C59): every file THADAM can give out, in one place. No new export: each link
// is an existing route, and the server writes every download to the audit log. Files of one item (a website's payment
// risk, a bundle, a notice) are made from that item's screen, so this page says where.
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link } from '../app/router'
import { canOpen, href } from '../app/routes'
import { EXPORT_LIMIT, exportUrl, getRecordCounts, QUEUE_STEPS, type ExportFilter } from '../cases'
import { ErrorState, QueryView } from '../ui/States'
import { getBatches, getNewestReports } from '../reports'
import { BatchList, over } from './AllReports'
import { ReportList } from './ReportBox'
import s from './Today.module.css'
import { PageHead, WithInfo } from '../ui/Info'

const LEVELS = ['critical', 'high', 'medium', 'low', 'not_scored'] as const
const ALERT_LISTS = [['open', 'reports.al.open'], ['', 'reports.al.all']] as const

/** Files made from the screen of one item: what, and where it is made. */
const ONE = [['record', 'complaints', 'nav.intake'], ['payment', 'websites', 'nav.websites'],
  ['bundle', 'evidence', 'nav.evidence'], ['notice', 'notices', 'nav.notices']] as const

export default function ReportsPage({ me }: { me: Me }) {
  const { t } = useTranslation()
  const reader = canOpen(me.role, 'complaints')
  const audit = canOpen(me.role, 'audit')
  const alerts = (state: string, kind: string) => `/api/v1/alerts.${kind}${state ? `?state=${state}` : ''}`
  const pair = (label: string, url: (kind: string) => string) => (
    <li key={label} className={s.item}>
      <span>{label}</span>
      <span className="rowacts">
        <a className="file" href={url('csv')} download aria-label={`${label}: CSV`}>CSV</a>
        <a className="file" href={url('xlsx')} download aria-label={`${label}: Excel`}>Excel</a>
      </span>
    </li>
  )
  return (
    <div className={s.page}>
      <PageHead title={t('reports.title')} info={[t('reports.what'), t('reports.note')]} />
      <div className={s.reports}>
        {reader && (
          <section className={s.card} aria-labelledby="r-rec">
            <WithInfo about={t('reports.rec.title')} info={t('reports.rec.what')}><h2 id="r-rec" className={s.cardTitle}>{t('reports.rec.title')}</h2></WithInfo>
            <RecordFiles />
          </section>
        )}
        {reader && (
          <section className={s.card} aria-labelledby="r-al">
            <WithInfo about={t('reports.al.title')} info={t('reports.al.what')}><h2 id="r-al" className={s.cardTitle}>{t('reports.al.title')}</h2></WithInfo>
            <ul className={s.list}>{ALERT_LISTS.map(([state, label]) => pair(t(label), (kind) => alerts(state, kind)))}</ul>
          </section>
        )}
        {audit && (
          <section className={s.card} aria-labelledby="r-audit">
            <WithInfo about={t('reports.audit.title')} info={t('reports.audit.what')}><h2 id="r-audit" className={s.cardTitle}>{t('reports.audit.title')}</h2></WithInfo>
            <ul className={s.list}>
              <li className={s.item}><span>{t('reports.audit.all')}</span>
                <a className="file" href="/api/v1/audit/events.csv" download aria-label={`${t('reports.audit.title')}: CSV`}>CSV</a></li>
              <li className={s.item}><span>{t('reports.audit.filtered')}</span><Link to={href('audit')}>{t('reports.open', { what: t('nav.audit') })}</Link></li>
            </ul>
          </section>
        )}
        {reader && (
          <section className={`${s.card} ${s.wide}`} aria-labelledby="r-crep">
            <WithInfo about={t('creport.page.title')} info={t('creport.page.what')}><h2 id="r-crep" className={s.cardTitle}>{t('creport.page.title')}</h2></WithInfo>
            <CaseReports />
            <section className={s.sub} aria-labelledby="r-all"><h3 id="r-all">{t('creport.all.lists')}</h3><ListReports /></section>
          </section>
        )}
        {reader && (
          <section className={audit ? s.card : `${s.card} ${s.wide}`} aria-labelledby="r-one">
            <h2 id="r-one" className={s.cardTitle}>{t('reports.one.title')}</h2>
            <ul className={s.list}>
              {ONE.map(([key, route, name]) => (
                <li key={key} className={s.item}><span>{t(`reports.one.${key}`)}</span><Link to={href(route)}>{t('reports.open', { what: t(name) })}</Link></li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  )
}

/** F30b: every report of a list, as one ZIP each; made with "Generate all reports" on the complaints list. */
function ListReports() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['report-batches', 'newest'], queryFn: () => unwrap(getBatches(10)), staleTime: 0 })
  return (
    <QueryView query={q} lines={1} isEmpty={(x) => !x.batches.some(over)} empty={<p>{t('creport.all.none')}</p>}>
      {(x) => <BatchList batches={x.batches} />}
    </QueryView>
  )
}

/** F30: the newest finished complaint reports; they are made on the complaints list. */
function CaseReports() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['reports', 'newest'], queryFn: () => unwrap(getNewestReports(20)), staleTime: 0 })
  return (
    <QueryView query={q} lines={2} isEmpty={(x) => !x.reports.some((r) => r.state === 'ready')} empty={<p>{t('creport.page.none')}</p>}>
      {(x) => <ReportList reports={x.reports.filter((r) => r.state === 'ready').slice(0, 10)}
        named={(r) => <Link to={href('complaint', { id: r.revision_id })}>{r.ack_no}</Link>} />}
    </QueryView>
  )
}

/** The PS section C file of one list, narrowed by file, risk level or words. The number of records is read first, so
 * nobody downloads an error: the server refuses an empty list and a list over the limit. */
function RecordFiles() {
  const { t } = useTranslation()
  const [form, setForm] = useState<ExportFilter>({ step: 'all', level: '', find: '', batch: '' })
  const [filter, setFilter] = useState(form)
  useEffect(() => {
    const wait = setTimeout(() => setFilter(form), 400) // not one question for every letter
    return () => clearTimeout(wait)
  }, [form])
  const settled = filter === form
  const q = useQuery({ queryKey: ['record-counts', filter], queryFn: () => unwrap(getRecordCounts(filter)) })
  const n = settled ? q.data?.counts[filter.step] : undefined
  const set = (part: Partial<ExportFilter>) => setForm((old) => ({ ...old, ...part }))
  const name = t(`reports.step.${form.step}`)
  return (
    <>
      <div className={s.pick}>
        <div><label htmlFor="r-step">{t('reports.f.list')}</label>
          <select id="r-step" className="field" value={form.step} onChange={(e) => set({ step: e.target.value as ExportFilter['step'] })}>
            {QUEUE_STEPS.map((x) => <option key={x} value={x}>{t(`reports.step.${x}`)}</option>)}</select></div>
        <div><label htmlFor="r-level">{t('reports.f.level')}</label>
          <select id="r-level" className="field" value={form.level} onChange={(e) => set({ level: e.target.value as ExportFilter['level'] })}>
            <option value="">{t('reports.f.any_level')}</option>
            {LEVELS.map((x) => <option key={x} value={x}>{t(x === 'not_scored' ? 'risk.not_scored' : `risk.level.${x}`)}</option>)}</select></div>
        <div><label htmlFor="r-batch">{t('reports.f.batch')}</label>
          <input id="r-batch" className="field" inputMode="numeric" maxLength={12} value={form.batch}
            onChange={(e) => set({ batch: e.target.value.replace(/\D/g, '') })} /></div>
        <div><label htmlFor="r-find">{t('reports.f.find')}</label>
          <input id="r-find" className="field" maxLength={200} value={form.find} onChange={(e) => set({ find: e.target.value })} /></div>
      </div>
      {settled && q.isError ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : (
        <div className={s.item}>
          <span role="status">{n === undefined ? t('reports.f.counting')
            : n > EXPORT_LIMIT ? t('reports.f.too_many', { n: n.toLocaleString('en-US'), max: EXPORT_LIMIT.toLocaleString('en-US') })
              : t('reports.f.count', { count: n, shown: n.toLocaleString('en-US') })}</span>
          {n !== undefined && n > 0 && n <= EXPORT_LIMIT && (
            <span className="rowacts">
              <a className="file" href={exportUrl('csv', filter)} download aria-label={`${name}: CSV`}>CSV</a>
              <a className="file" href={exportUrl('xlsx', filter)} download aria-label={`${name}: Excel`}>Excel</a>
            </span>
          )}
        </div>
      )}
    </>
  )
}
