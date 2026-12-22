// One stored evidence file: what it is, when it was stored, its SHA-256 and size, and a download that goes through
// the audited file route (every read is logged). Files from websites are never opened inline as pages.
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Hash } from './Hash'
import { Icon } from './Icon'
import s from './EvidenceCard.module.css'

export function EvidenceCard({ kind, sha256, size, at, children }: {
  kind: string
  sha256: string
  size?: number | null
  at?: string | null
  children?: ReactNode
}) {
  const { t } = useTranslation()
  return (
    <article className={s.card}>
      <header className={s.head}>
        <b>{kind}</b>
        {at && <span className={s.meta}>{at}</span>}
        {size != null && <span className={s.meta}>{t('ui.evidence.size', { size: size.toLocaleString('en-US') })}</span>}
      </header>
      <Hash value={sha256} />
      {children}
      <p className={s.actions}>
        <a href={`/api/v1/blobs/${sha256}`} download><Icon name="download" /> {t('ui.evidence.download')}</a>
        <span className={s.meta}>{t('ui.evidence.logged')}</span>
      </p>
    </article>
  )
}
