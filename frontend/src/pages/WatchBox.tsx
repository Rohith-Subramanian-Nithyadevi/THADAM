// F23: on the case view, whether this website is watched, and (Analyst, Reviewer) a way to start watching it.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { listTargets, watch, type Tier } from '../monitoring'
import { when } from '../components/CaseBits'
import { useLoad, useRefusal } from '../components/load'

export default function WatchBox({ site, me, onSessionEnded }: { site: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => listTargets(site), [site]), onSessionEnded)
  const refusal = useRefusal()
  const [tier, setTier] = useState<Tier>('daily')
  const [error, setError] = useState<string | null>(null)
  const target = state.data?.targets.find((x) => x.active)
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  if (state.loading || state.error) return null
  const start = async () => {
    setError(null)
    const r = await watch(site, tier)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    void state.reload()
  }
  return (
    <div className="box">
      <h3>{t('monitoring.box_title')}</h3>
      {target ? (
        <p>{t('monitoring.box_watched', { tier: t(`monitoring.tier.${target.tier}`), next: when(target.next_due_at) })}</p>
      ) : (
        <>
          <p>{t('monitoring.box_not')}</p>
          {officer && (
            <p>
              <label htmlFor="watch-tier">{t('monitoring.col.tier')}</label>{' '}
              <select id="watch-tier" value={tier} onChange={(e) => setTier(e.target.value as Tier)}>
                {(['hourly', 'daily', 'weekly'] as Tier[]).map((k) => <option key={k} value={k}>{t(`monitoring.tier.${k}`)}</option>)}
              </select>{' '}
              <button type="button" className="act" onClick={() => void start()}>{t('monitoring.watch')}</button>
            </p>
          )}
          {error && <p className="err" role="alert">{error}</p>}
        </>
      )}
    </div>
  )
}
