// A SHA-256 shown short (first 12 and last 4 characters) with a Copy button; the whole value is in the accessible
// text and the tooltip, so nothing is hidden. Evidence integrity depends on the full value, never the short one.
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon } from './Icon'
import s from './Hash.module.css'

export function shortHash(hex: string): string {
  return hex.length > 20 ? `${hex.slice(0, 12)}…${hex.slice(-4)}` : hex
}

export function Hash({ value, label = 'SHA-256' }: { value: string; label?: string }) {
  const { t } = useTranslation()
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied('yes')
    } catch {
      setCopied('no') // clipboard blocked: the full value can still be selected from the tooltip/screen reader text
    }
  }
  return (
    <span className={s.hash}>
      <span className={s.label}>{label}</span>{' '}
      <code className={s.value} title={value}><span aria-hidden="true">{shortHash(value)}</span><span className="sr-only">{value}</span></code>
      <button type="button" className={s.copy} onClick={() => void copy()} aria-label={t('ui.hash.copy', { label })}>
        <Icon name="copy" size={14} />
      </button>
      {copied && <span className={s.done} role="status">{t(copied === 'yes' ? 'ui.hash.copied' : 'ui.hash.not_copied')}</span>}
    </span>
  )
}
