// Loading and refusal messages shared by the Case view's parts.
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Call } from '../api'

/** Loads something for the case; a signed-out answer ends the session, any other failure is shown as a failure. */
export function useLoad<T>(load: () => Promise<Call<T>>, onSessionEnded: () => void) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<{ status: number; detail?: string } | null>(null)
  const reload = useCallback(async () => {
    const r = await load()
    if (r.kind === 'signed_out') return onSessionEnded()
    setData(r.kind === 'ok' ? r.value : null)
    setError(r.kind === 'ok' ? null : { status: r.kind === 'error' ? r.status : 0, detail: r.kind === 'error' ? r.detail : undefined })
  }, [load, onSessionEnded])
  useEffect(() => { void reload() }, [reload])
  return { data, error, reload, loading: data === null && error === null }
}

export function Loading({ state, children }: { state: { loading: boolean; error: unknown; reload: () => void }; children?: ReactNode }) {
  const { t } = useTranslation()
  if (state.loading) return <p className="small" role="status">{t('case.loading')}</p>
  if (state.error) {
    return (
      <p className="err" role="alert">{t('case.load_failed')}{' '}
        <button type="button" className="linkish" onClick={() => state.reload()}>{t('queue.again')}</button>
      </p>
    )
  }
  return <>{children}</>
}

/** Turns a refusal code into a plain sentence; an unknown code is shown as it is. */
export function useRefusal() {
  const { t } = useTranslation()
  return (r: Call<unknown>): string => {
    if (r.kind === 'unreachable') return t('intake.unreachable')
    const code = r.kind === 'error' ? r.detail ?? `http_${r.status}` : ''
    return t(`refused.${code}`, { defaultValue: t('refused.other', { code }) })
  }
}
