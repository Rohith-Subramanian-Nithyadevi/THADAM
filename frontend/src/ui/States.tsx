// Loading, empty and error states for any part of a screen (Stage 2 design §6.5).
// - Loading keeps the space of what is coming (no jumping) and is announced once.
// - Empty says what is empty and, where there is one, the next step.
// - An error says what failed in plain words and offers Try again; it is never shown as "nothing found".
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { UseQueryResult } from '@tanstack/react-query'
import { ApiError } from '../api/query'
import { Button } from './Button'
import { Fingerprint } from './Fingerprint'
import { Message } from './Message'
import s from './States.module.css'

export function LoadingState({ lines = 3, label }: { lines?: number; label?: string }) {
  const { t } = useTranslation()
  return (
    <div className={s.loading} role="status" aria-live="polite">
      <span className="sr-only">{label ?? t('ui.state.loading')}</span>
      {Array.from({ length: lines }, (_, i) => <span key={i} className={s.bar} aria-hidden="true" />)}
    </div>
  )
}

export function EmptyState({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={s.empty}>
      <Fingerprint variant="full" quiet className={s.emptyPrint} />
      <div>
        <p className={s.emptyTitle}>{title}</p>
        {children && <p className={s.emptyText}>{children}</p>}
        {action && <div className={s.emptyAction}>{action}</div>}
      </div>
    </div>
  )
}

/** The sentence for a failed call: refusal codes go through the existing refused.* sentences. */
export function useErrorText() {
  const { t } = useTranslation()
  return (e: unknown): string => {
    if (!(e instanceof ApiError)) return t('ui.state.failed')
    if (e.kind === 'unreachable') return t('intake.unreachable')
    if (e.kind === 'not_found') return t('ui.state.not_found')
    if (e.kind === 'signed_out') return t('ui.state.signed_out')
    const code = e.code ?? `http_${e.status}`
    return t(`refused.${code}`, { defaultValue: t('ui.state.refused', { code }) })
  }
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useTranslation()
  const text = useErrorText()
  return (
    <Message tone="error" action={onRetry && <Button kind="text" size="sm" onClick={onRetry}>{t('ui.again')}</Button>}>
      {text(error)}
    </Message>
  )
}

/** Shows loading, error or the data of one query. `isEmpty` decides when the empty state is shown instead. */
export function QueryView<T>({ query, children, empty, isEmpty, lines }: {
  query: UseQueryResult<T>
  children: (data: T) => ReactNode
  empty?: ReactNode
  isEmpty?: (data: T) => boolean
  lines?: number
}) {
  if (query.isPending) return <LoadingState lines={lines} />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  if (empty !== undefined && isEmpty?.(query.data)) return <>{empty}</>
  return <>{children(query.data)}</>
}
