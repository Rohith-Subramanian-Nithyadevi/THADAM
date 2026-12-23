// Stage 7 (Stage 2 design S16; DECISIONS C59): every file THADAM can give out, in one place. No new export: each link
// is an existing route, and the server writes every download to the audit log. Files of one item (a website's payment
// risk, a bundle, a notice) are made from that item's screen, so this page says where.
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { Link } from '../app/router'
import { canOpen, href } from '../app/routes'
import s from './Today.module.css'
import { PageHead, WithInfo } from '../ui/Info'

const RECORD_LISTS = [['all', 'reports.rec.all'], ['to_decide', 'reports.rec.to_decide'], ['done', 'reports.rec.done']] as const
const ALERT_LISTS = [['open', 'reports.al.open'], ['', 'reports.al.all']] as const

/** Files made from the screen of one item: what, and where it is made. */
const ONE = [['record', 'complaints', 'nav.intake'], ['payment', 'websites', 'nav.websites'],
  ['bundle', 'evidence', 'nav.evidence'], ['notice', 'notices', 'nav.notices']] as const

export default function ReportsPage({ me }: { me: Me }) {
  const { t } = useTranslation()
  const reader = canOpen(me.role, 'complaints')
  const audit = canOpen(me.role, 'audit')
  const records = (step: string, kind: string) => `/api/v1/output-records.${kind}?step=${step}`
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
            <ul className={s.list}>{RECORD_LISTS.map(([step, label]) => pair(t(label), (kind) => records(step, kind)))}</ul>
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
