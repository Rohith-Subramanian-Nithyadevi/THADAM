// Small pieces shared by the Triage queue and the Case view. Colour never stands alone: every badge carries its word.
import { useTranslation } from 'react-i18next'
import type { ScoreNumbers, WebsiteType } from '../cases'

export const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false }) : '–'

const LEVEL_CLASS = { low: 'lv-low', medium: 'lv-medium', high: 'lv-high', critical: 'lv-critical' } as const
const STATUS_CLASS: Record<string, string> = {
  blacklisted: 'st-down', under_monitoring: 'lv-medium', previously_reported: 'st-pending', previously_actioned: 'st-pending',
  whitelisted_benign: 'st-ok', new: 'st-unknown',
}

/** No score, or no criterion could be checked: said in words, never shown as low risk. */
export function LevelBadge({ score }: { score: ScoreNumbers | null }) {
  const { t } = useTranslation()
  if (!score) return <span className="badge st-unknown">{t('risk.not_scored')}</span>
  if (score.red_flag_pct === null && !score.level) return <span className="badge st-unknown">{t('risk.not_enough')}</span>
  if (!score.level) return <span className="badge st-unknown">{t('risk.no_level')}</span>
  return <span className={`badge ${LEVEL_CLASS[score.level]}`}>{t(`risk.level.${score.level}`)}</span>
}

export function StatusBadge({ status }: { status: string }) {
  const { t } = useTranslation()
  return (
    <span className={`badge ${STATUS_CLASS[status] ?? 'st-unknown'}`}>{t(`status_label.${status}`, { defaultValue: status })}</span>
  )
}

export function useLabel() {
  const { i18n } = useTranslation()
  const ta = i18n.language === 'ta'
  return {
    ta,
    type: (w: WebsiteType) => (ta ? w.label_ta : w.label_ps),
    pick: (en: string, tam: string) => (ta ? tam : en),
  }
}

/** A field name from the problem statement: always its exact English words; in Tamil its meaning is written under it. */
export function PsField({ name }: { name: string }) {
  const { t, i18n } = useTranslation()
  const key = `ps_field.${name}`
  return <>{name}{i18n.language === 'ta' && i18n.exists(key) && <span className="small meaning">{t(key)}</span>}</>
}

/** Evidence and lookup values are data from outside: shown as plain text, never as a link or as HTML. */
export function Value({ v }: { v: unknown }) {
  const { t } = useTranslation()
  if (v === null || v === undefined || v === '') return <>–</>
  if (typeof v === 'boolean') return <>{t(v ? 'case.yes' : 'case.no')}</>
  if (typeof v !== 'object') return <span className="wrap">{String(v)}</span>
  if (Array.isArray(v)) {
    return v.length === 0 ? <>–</> : <ul className="vals">{v.map((x, i) => <li key={i}><Value v={x} /></li>)}</ul>
  }
  const rows = Object.entries(v as Record<string, unknown>).filter(([, x]) => x !== null && x !== '')
  if (rows.length === 0) return <>–</>
  return (
    <dl className="vals">
      {rows.map(([k, x]) => (
        <div key={k}>
          <dt>{k.replace(/_/g, ' ')}</dt>
          <dd><Value v={x} /></dd>
        </div>
      ))}
    </dl>
  )
}
