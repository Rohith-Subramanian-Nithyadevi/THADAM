// One fact with where it came from. A missing value is never blank: "None" (checked, nothing there) and "Unknown"
// (could not check, with the reason) are different words, and Unknown is never "not found" or "safe".
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Badge } from './Badge'
import s from './Fact.module.css'

export type FactState = 'available' | 'none' | 'unknown'

export function Fact({ label, state = 'available', value, reason, source }: {
  label: ReactNode
  state?: FactState
  value?: ReactNode
  reason?: string | null
  source?: string | null
}) {
  const { t } = useTranslation()
  return (
    <div className={s.fact}>
      <dt className={s.label}>{label}</dt>
      <dd className={s.value}>
        {state === 'available' ? (value ?? '–') : (
          <>
            <Badge family="status" tone={state === 'unknown' ? 'unknown' : 'neutral'}>{t(`ui.fact.${state}`)}</Badge>
            {reason && <span className={s.reason}> {reason}</span>}
          </>
        )}
        {source && <span className={s.source}>{t('ui.fact.source', { source })}</span>}
      </dd>
    </div>
  )
}

/** A list of facts (a description list). */
export function FactList({ children, label }: { children: ReactNode; label?: string }) {
  return <dl className={s.list} aria-label={label}>{children}</dl>
}
