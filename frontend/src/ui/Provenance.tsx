// The one visual rule for AI vs officer (Stage 2 design §6.2, C55 d).
// AiBlock: dashed grey edge, grey fill, the words "AI suggestion: check before use". Never navy, red or green.
// DecidedBy: solid navy edge, the officer's name, role and time. Only people decide.
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import s from './Provenance.module.css'

export function AiBlock({ title, meta, children }: { title?: ReactNode; meta?: ReactNode; children: ReactNode }) {
  const { t } = useTranslation()
  return (
    <section className={s.ai} aria-label={t('ui.ai.region')}>
      <p className={s.aiLabel}><span className={s.aiChip}>{t('ui.ai.chip')}</span> {t('ui.ai.label')}</p>
      {title && <h3 className={s.title}>{title}</h3>}
      <div>{children}</div>
      {meta && <p className={s.meta}>{meta}</p>}
    </section>
  )
}

/** Inline marker for a single AI value inside a table or sentence: "AI: Fake banking website". */
export function AiValue({ children }: { children: ReactNode }) {
  const { t } = useTranslation()
  return <span className={s.aiValue}><span className={s.aiPrefix}>{t('ui.ai.prefix')}</span> {children}</span>
}

export function DecidedBy({ name, role, when, children }: { name: string; role: string; when: string; children?: ReactNode }) {
  const { t } = useTranslation()
  return (
    <section className={s.human} aria-label={t('ui.human.region')}>
      <p className={s.humanLabel}>{t('ui.human.by', { name, role, when })}</p>
      {children && <div>{children}</div>}
    </section>
  )
}
