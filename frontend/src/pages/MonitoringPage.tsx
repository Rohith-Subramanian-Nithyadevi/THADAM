// F23: watched websites and their alerts (PS (p)). Read: Analyst, Reviewer, Auditor; act: Analyst, Reviewer.
// Stage 7 (S14, C59): two tabs, Alerts and Watched sites; the tab and the alert state live in the address, and each
// website opens its profile in THADAM (the address is text, never a link to the site).
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { acknowledge, alertsUrl, changeTarget, checkNow, listAlerts, listChange, listTargets, shown, type Alert, type Target, type Tier } from '../monitoring'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { PageHead } from '../ui/Info'
import { EmptyState } from '../ui/States'

type AlertState = '' | 'open' | 'acknowledged'

const LEVEL: Record<Alert['severity'], string> = { high: 'lv-high', medium: 'lv-medium', low: 'lv-low' }

export default function MonitoringPage({ me, onSessionEnded }: { me: Me; onSessionEnded: () => void }) {
  const { t, i18n } = useTranslation()
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  const { search } = useLocation()
  const tab = search.get('tab') === 'watched' ? 'watched' : 'alerts'
  const asked = search.get('state')
  const filter: AlertState = asked === 'all' ? '' : asked === 'acknowledged' ? 'acknowledged' : 'open'
  const targets = useLoad(useCallback(() => listTargets(), []), onSessionEnded)
  const alerts = useLoad(useCallback(() => listAlerts(filter), [filter]), onSessionEnded)
  const refusal = useRefusal()
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [notes, setNotes] = useState<Record<number, string | undefined>>({})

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
  // A stored result code or kind of detail is shown in words; a page's fingerprint is cut short (the download has all of it).
  const text = (v: string) => {
    if (/^[0-9a-f]{40,64}$/.test(v)) return t('monitoring.version', { code: v.slice(0, 8) })
    const kind = /^([a-z_]+):(.+)$/.exec(v)
    if (kind && i18n.exists(`indicator.${kind[1]}`)) return <><span className="small">{t(`indicator.${kind[1]}`)}</span>{' '}<span className="idv">{kind[2]}</span></>
    return t(`outcome.${v}`, { defaultValue: v })
  }
  const words = (v: unknown) => (typeof v === 'string' ? text(v) : shown(v, none))
  const cell = (a: Alert, side: 'gone' | 'came') => {
    const change = listChange(a.before, a.after)
    if (!change) return words(side === 'gone' ? a.before : a.after)
    const list = change[side]
    return (
      <>
        {list.length === 0 ? <span className="small">{t(`monitoring.${side}_none`)}</span>
          : <ul className="plainlist">{list.map((x, i) => <li key={i}>{words(x)}</li>)}</ul>}
        {side === 'came' && change.same > 0 && <div className="small">{t('monitoring.same', { count: change.same })}</div>}
      </>
    )
  }
  const site = (id: number, value: string) => <Link to={href('website', { id })} className="mono wrap">{value}</Link>
  const open = targets.data?.targets.filter((x) => x.active).length

  return (
    <>
      <PageHead title={t('monitoring.title')} info={[t('monitoring.what'), t('monitoring.next'), t('monitoring.levels')]} tag="PLACEHOLDER - NOT THE OFFICIAL SCHEMA" />
      {error && <p className="err" role="alert">{error}</p>}
      {done && <p className="done" role="status">{done}</p>}
      <div className="partline">
      <div className="tabs" role="group" aria-label={t('monitoring.parts')}>
        <button type="button" aria-pressed={tab === 'alerts'} onClick={() => setSearch({ tab: null }, { push: true })}>{t('monitoring.alerts')}</button>
        <button type="button" aria-pressed={tab === 'watched'} onClick={() => setSearch({ tab: 'watched' }, { push: true })}>
          {t('monitoring.watched')}{open !== undefined ? ` (${open})` : ''}</button>
      </div>
      {tab === 'alerts' && <div className="tools">
        <label htmlFor="al-state">{t('monitoring.show')}</label>
        <select id="al-state" value={filter} onChange={(e) => setSearch({ state: e.target.value === 'open' ? null : e.target.value || 'all' }, { push: true })}>
          <option value="open">{t('monitoring.state.open')}</option>
          <option value="acknowledged">{t('monitoring.state.acknowledged')}</option>
          <option value="">{t('monitoring.state.all')}</option>
        </select>
        <a className="file" href={alertsUrl('csv', filter)} download>{t('monitoring.download_csv')}</a>
        <a className="file" href={alertsUrl('xlsx', filter)} download>{t('monitoring.download_xlsx')}</a>
      </div>}
      </div>
      {tab === 'watched' && (<>
      <Loading state={targets}>
        {(targets.data?.targets.length ?? 0) === 0 ? <EmptyState title={t('monitoring.no_targets')} /> : (
          <div className="box list">
            <table aria-label={t('monitoring.watched')}>
              <thead><tr>
                <th scope="col">{t('monitoring.col.website')}</th><th scope="col">{t('monitoring.col.tier')}</th>
                <th scope="col">{t('monitoring.col.last')}</th><th scope="col">{t('monitoring.col.next')}</th>
                <th scope="col">{t('monitoring.col.open')}</th>
                <th scope="col"><span className="sr-only">{t('monitoring.col.actions')}</span></th></tr></thead>
              <tbody>{targets.data?.targets.map((x: Target) => (
                <tr key={x.id}>
                  <td>{site(x.website_id, x.website)}{!x.active && <div className="small">{t('monitoring.stopped')}</div>}</td>
                  <td>{officer && x.active ? (
                    <select aria-label={t('monitoring.tier_of', { site: x.website })} value={x.tier}
                      onChange={(e) => void act(changeTarget(x.id, { tier: e.target.value as Tier }), t('monitoring.saved'))}>
                      {(['hourly', 'daily', 'weekly'] as Tier[]).map((k) => <option key={k} value={k}>{t(`monitoring.tier.${k}`)}</option>)}
                    </select>) : t(`monitoring.tier.${x.tier}`)}</td>
                  <td>{x.checking ? t('monitoring.checking') : x.last_run_at ? when(x.last_run_at) : t('monitoring.never')}</td>
                  <td>{x.active ? when(x.next_due_at) : '-'}</td>
                  <td>{x.open_alerts}</td>
                  <td>{officer && x.active && (
                    <div className="rowacts end">
                      <button type="button" className="linkish" disabled={x.checking} aria-label={t('monitoring.check_one', { site: x.website })}
                        onClick={() => void act(checkNow(x.id), t('monitoring.check_started'))}>{t('monitoring.check')}</button>
                      <button type="button" className="linkish" aria-label={t('monitoring.stop_one', { site: x.website })}
                        onClick={() => void act(changeTarget(x.id, { active: false }), t('monitoring.stopped_msg'))}>{t('monitoring.stop')}</button>
                    </div>)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loading>
      </>)}
      {tab === 'alerts' && (<>
      <Loading state={alerts}>
        {(alerts.data?.alerts.length ?? 0) === 0 ? <p className="box body pad">{t('monitoring.no_alerts')}</p> : (
          <div className="box list">
            <table aria-label={t('monitoring.alerts')} className="changes">
              <thead><tr>
                <th scope="col">{t('monitoring.col.when')}</th><th scope="col" style={{ minWidth: 180 }}>{t('monitoring.col.website')}</th>
                <th scope="col">{t('monitoring.col.change')}</th><th scope="col">{t('monitoring.col.before')}</th>
                <th scope="col">{t('monitoring.col.after')}</th><th scope="col">{t('monitoring.col.state')}</th></tr></thead>
              <tbody>{alerts.data?.alerts.map((a) => (
                <tr key={a.id}>
                  <td className="nw">{when(a.detected_at)}</td>
                  <td>{site(a.website_id, a.website)}</td>
                  <td><b>{name(a)}</b><div style={{ marginTop: 6 }}><span className={`badge ${LEVEL[a.severity]}`}>{t(`monitoring.level.${a.severity}`)}</span></div></td>
                  <td className="wrap">{cell(a, 'gone')}</td>
                  <td className="wrap">{cell(a, 'came')}</td>
                  <td>{a.state === 'open' ? (officer ? (
                    <div className="seen">
                      {notes[a.id] !== undefined && <input type="text" className="field" autoFocus maxLength={1000} aria-label={t('monitoring.note_for', { site: a.website })}
                        placeholder={t('monitoring.note')} value={notes[a.id]} onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })} />}
                      <button type="button" className="plain" onClick={() => void act(acknowledge(a.id, notes[a.id] ?? ''), t('monitoring.acked'))}>{t('monitoring.ack')}</button>
                      {notes[a.id] === undefined && <button type="button" className="linkish" onClick={() => setNotes({ ...notes, [a.id]: '' })}>{t('monitoring.add_note')}</button>}
                    </div>) : t('monitoring.state.open')) : (
                    <span className="small">{t('monitoring.acked_by', { who: a.acknowledged_by, at: a.acknowledged_at ? when(a.acknowledged_at) : '' })}{a.note ? `: ${a.note}` : ''}</span>)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loading>
      </>)}
    </>
  )
}
