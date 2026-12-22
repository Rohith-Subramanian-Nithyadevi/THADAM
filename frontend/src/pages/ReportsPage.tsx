// Stage 7 (Stage 2 design S16; DECISIONS C59): every file THADAM can give out, in one place. No new export: each link
// is an existing route, and the server writes every download to the audit log. Files of one item (a website's payment
// risk, a bundle, a notice) are made from that item's screen, so this page says where.
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { Link } from '../app/router'
import { canOpen, href } from '../app/routes'
import s from './Today.module.css'

const RECORD_LISTS = [['all', 'reports.rec.all'], ['to_decide', 'reports.rec.to_decide'], ['done', 'reports.rec.done']] as const
const ALERT_LISTS = [['open', 'reports.al.open'], ['', 'reports.al.all']] as const

export default function ReportsPage({ me }: { me: Me }) {
  const { t } = useTranslation()
  const reader = canOpen(me.role, 'queue')
  const audit = canOpen(me.role, 'audit')
  const records = (step: string, kind: string) => `/api/v1/output-records.${kind}?step=${step}`
  const alerts = (state: string, kind: string) => `/api/v1/alerts.${kind}${state ? `?state=${state}` : ''}`
  return (
    <div className={s.page}>
      <h1>{t('reports.title')}</h1>
      <p className="what">{t('reports.what')}</p>
      <div className={s.groups}>
        {reader && (
          <section className={s.card} aria-labelledby="r-rec">
            <h2 id="r-rec" className={s.cardTitle}>{t('reports.rec.title')}</h2>
            <p className="small">{t('reports.rec.what')}</p>
            <ul className={s.list}>
              {RECORD_LISTS.map(([step, label]) => (
                <li key={step} className={s.item}>
                  <span>{t(label)}</span>
                  <span className={s.links}>
                    <a href={records(step, 'csv')} download aria-label={`${t(label)}: CSV`}>CSV</a>
                    <a href={records(step, 'xlsx')} download aria-label={`${t(label)}: Excel`}>Excel</a>
                  </span>
                </li>
              ))}
            </ul>
            <p className="small">{t('reports.rec.filtered')} <Link to={href('queue')}>{t('nav.queue')}</Link></p>
          </section>
        )}
        {reader && (
          <section className={s.card} aria-labelledby="r-al">
            <h2 id="r-al" className={s.cardTitle}>{t('reports.al.title')}</h2>
            <p className="small">{t('reports.al.what')}</p>
            <ul className={s.list}>
              {ALERT_LISTS.map(([state, label]) => (
                <li key={label} className={s.item}>
                  <span>{t(label)}</span>
                  <span className={s.links}>
                    <a href={alerts(state, 'csv')} download aria-label={`${t(label)}: CSV`}>CSV</a>
                    <a href={alerts(state, 'xlsx')} download aria-label={`${t(label)}: Excel`}>Excel</a>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
        {audit && (
          <section className={s.card} aria-labelledby="r-audit">
            <h2 id="r-audit" className={s.cardTitle}>{t('reports.audit.title')}</h2>
            <p className="small">{t('reports.audit.what')}</p>
            <p className={s.links}>
              <a href="/api/v1/audit/events.csv" download aria-label={`${t('reports.audit.title')}: CSV`}>CSV</a>
              <Link to={href('audit')}>{t('reports.audit.filtered')}</Link>
            </p>
          </section>
        )}
        {reader && (
          <section className={s.card} aria-labelledby="r-one">
            <h2 id="r-one" className={s.cardTitle}>{t('reports.one.title')}</h2>
            <ul className={s.list}>
              <li className={s.item}><span>{t('reports.one.record')}</span><span className={s.links}><Link to={href('queue')}>{t('nav.queue')}</Link></span></li>
              <li className={s.item}><span>{t('reports.one.payment')}</span><span className={s.links}><Link to={href('websites')}>{t('nav.websites')}</Link></span></li>
              <li className={s.item}><span>{t('reports.one.bundle')}</span><span className={s.links}><Link to={href('evidence')}>{t('nav.evidence')}</Link></span></li>
              <li className={s.item}><span>{t('reports.one.notice')}</span><span className={s.links}><Link to={href('notices')}>{t('nav.notices')}</Link></span></li>
            </ul>
          </section>
        )}
      </div>
      <p className="small">{t('reports.note')}</p>
    </div>
  )
}
