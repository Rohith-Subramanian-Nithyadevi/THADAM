// F23: watched websites and their alerts (PS (p)). Read: Analyst, Reviewer, Auditor; act: Analyst, Reviewer.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { acknowledge, alertsUrl, changeTarget, checkNow, listAlerts, listTargets, shown, type Alert, type Target, type Tier } from '../monitoring'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'

const LEVEL: Record<Alert['severity'], string> = { high: 'lv-high', medium: 'lv-medium', low: 'lv-low' }

export default function MonitoringPage({ me, onSessionEnded }: { me: Me; onSessionEnded: () => void }) {
  const { t, i18n } = useTranslation()
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  const [filter, setFilter] = useState<'' | 'open' | 'acknowledged'>('open')
  const targets = useLoad(useCallback(() => listTargets(), []), onSessionEnded)
  const alerts = useLoad(useCallback(() => listAlerts(filter), [filter]), onSessionEnded)
  const refusal = useRefusal()
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [notes, setNotes] = useState<Record<number, string>>({})

  const act = async (call: Promise<import('../api').Call<unknown>>, message: string) => {
    setError(null)
    setDone(null)
    const r = await call
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setDone(message)
    void targets.reload()
    void alerts.reload()
  }
  const name = (a: Alert) => (i18n.language === 'ta' ? a.name_ta : a.name_en)
  const none = t('monitoring.none_found')

  return (
    <>
      <h1>{t('monitoring.title')}</h1>
      <p className="what">{t('monitoring.what')}</p>
      <p className="next">{t('monitoring.next')}</p>
      {error && <p className="err" role="alert">{error}</p>}
      {done && <p className="small" role="status">{done}</p>}
      <h2 className="part">{t('monitoring.watched')}</h2>
      <Loading state={targets}>
        {(targets.data?.targets.length ?? 0) === 0 ? <p>{t('monitoring.no_targets')}</p> : (
          <div className="box list">
            <table aria-label={t('monitoring.watched')}>
              <thead><tr>
                <th scope="col">{t('monitoring.col.website')}</th><th scope="col">{t('monitoring.col.tier')}</th>
                <th scope="col">{t('monitoring.col.last')}</th><th scope="col">{t('monitoring.col.next')}</th>
                <th scope="col">{t('monitoring.col.open')}</th>
                <th scope="col"><span className="sr-only">{t('monitoring.col.actions')}</span></th></tr></thead>
              <tbody>{targets.data?.targets.map((x: Target) => (
                <tr key={x.id}>
                  <td className="mono">{x.website}{!x.active && <div className="small">{t('monitoring.stopped')}</div>}</td>
                  <td>{officer && x.active ? (
                    <select aria-label={t('monitoring.tier_of', { site: x.website })} value={x.tier}
                      onChange={(e) => void act(changeTarget(x.id, { tier: e.target.value as Tier }), t('monitoring.saved'))}>
                      {(['hourly', 'daily', 'weekly'] as Tier[]).map((k) => <option key={k} value={k}>{t(`monitoring.tier.${k}`)}</option>)}
                    </select>) : t(`monitoring.tier.${x.tier}`)}</td>
                  <td>{x.checking ? t('monitoring.checking') : x.last_run_at ? when(x.last_run_at) : t('monitoring.never')}</td>
                  <td>{x.active ? when(x.next_due_at) : '-'}</td>
                  <td>{x.open_alerts}</td>
                  <td className="acts">{officer && x.active && (
                    <>
                      <button type="button" className="linkish" disabled={x.checking} aria-label={t('monitoring.check_one', { site: x.website })}
                        onClick={() => void act(checkNow(x.id), t('monitoring.check_started'))}>{t('monitoring.check')}</button>{' '}
                      <button type="button" className="linkish" aria-label={t('monitoring.stop_one', { site: x.website })}
                        onClick={() => void act(changeTarget(x.id, { active: false }), t('monitoring.stopped_msg'))}>{t('monitoring.stop')}</button>
                    </>)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loading>
      <h2 className="part">{t('monitoring.alerts')}</h2>
      <p>
        <label htmlFor="al-state">{t('monitoring.show')}</label>{' '}
        <select id="al-state" value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}>
          <option value="open">{t('monitoring.state.open')}</option>
          <option value="acknowledged">{t('monitoring.state.acknowledged')}</option>
          <option value="">{t('monitoring.state.all')}</option>
        </select>{' '}
        <a href={alertsUrl('csv', filter)} download>{t('monitoring.download_csv')}</a>{' · '}
        <a href={alertsUrl('xlsx', filter)} download>{t('monitoring.download_xlsx')}</a>
      </p>
      <p className="small">{t('monitoring.levels')}</p>
      <Loading state={alerts}>
        {(alerts.data?.alerts.length ?? 0) === 0 ? <p>{t('monitoring.no_alerts')}</p> : (
          <div className="box list">
            <table aria-label={t('monitoring.alerts')}>
              <thead><tr>
                <th scope="col">{t('monitoring.col.when')}</th><th scope="col">{t('monitoring.col.website')}</th>
                <th scope="col">{t('monitoring.col.change')}</th><th scope="col">{t('monitoring.col.before')}</th>
                <th scope="col">{t('monitoring.col.after')}</th><th scope="col">{t('monitoring.col.state')}</th></tr></thead>
              <tbody>{alerts.data?.alerts.map((a) => (
                <tr key={a.id}>
                  <td>{when(a.detected_at)}</td>
                  <td className="mono">{a.website}</td>
                  <td>{name(a)}<div><span className={`badge ${LEVEL[a.severity]}`}>{t(`monitoring.level.${a.severity}`)}</span></div></td>
                  <td className="mono small">{shown(a.before, none)}</td>
                  <td className="mono small">{shown(a.after, none)}</td>
                  <td>{a.state === 'open' ? (officer ? (
                    <>
                      <input type="text" maxLength={1000} aria-label={t('monitoring.note_for', { n: a.id })} value={notes[a.id] ?? ''}
                        onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })} />{' '}
                      <button type="button" className="act" onClick={() => void act(acknowledge(a.id, notes[a.id] ?? ''), t('monitoring.acked'))}>{t('monitoring.ack')}</button>
                    </>) : t('monitoring.state.open')) : (
                    <span className="small">{t('monitoring.acked_by', { who: a.acknowledged_by, at: a.acknowledged_at ? when(a.acknowledged_at) : '' })}{a.note ? `: ${a.note}` : ''}</span>)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loading>
    </>
  )
}
