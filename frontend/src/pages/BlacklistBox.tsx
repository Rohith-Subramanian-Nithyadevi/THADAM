// F16: the blacklist answer for one domain, PS (f): five states and the eight listed items, in the PS order.
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { getBlacklist, type BlacklistState } from '../cases'
import { useLabel, when } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'
import { WithInfo } from '../ui/Info'

const BADGE: Record<BlacklistState, string> = {
  confirmed_blacklisted: 'st-down', reported: 'lv-medium', suspected: 'lv-medium', not_found: 'st-pending', unknown: 'st-unknown',
}

export default function BlacklistBox({ site, onSessionEnded }: { site: number; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const state = useLoad(useCallback(() => getBlacklist(site), [site]), onSessionEnded)
  const b = state.data
  const none = t('blacklist.none')
  const time = b?.items.blacklist_time
  const rows: [string, React.ReactNode][] = !b ? [] : [
    ['domain', b.items.blacklisted_domain ? <span className="mono wrap">{b.items.blacklisted_domain}</span> : none],
    ['source', b.items.source ?? none],
    ['time', time ? <>{time.listed_at ? t('blacklist.listed', { when: when(time.listed_at) }) : t('blacklist.not_stated')}
      <div className="small">{t('blacklist.copy', { when: when(time.copy_refreshed_at) })}</div></> : none],
    ['category', b.items.category ?? none],
    ['reliability', b.items.reliability === null ? none : Number(b.items.reliability).toFixed(2)],
    ['complaints', b.items.previous_complaints],
    ['actions', b.items.previous_actions],
    ['related', b.items.related_blacklisted.length === 0 ? none : (
      <ul className="vals">{b.items.related_blacklisted.map((r) => (
        <li key={r.domain + r.link}><span className="mono wrap">{r.domain}</span> <span className="small">{t(`blacklist.why.${r.link}`, { defaultValue: r.why })}</span></li>))}</ul>)],
    ['asked', b.sources.length === 0 ? t('blacklist.no_sources') : (
      <ul className="vals">{b.sources.map((s) => (
        <li key={s.source}>{s.name}: {t(!s.current ? 'blacklist.src_old' : s.listed ? 'blacklist.src_listed' : 'blacklist.src_clear')}
          {s.refreshed_at && <span className="small"> ({t('blacklist.copy', { when: when(s.refreshed_at) })})</span>}</li>))}</ul>)],
  ]
  return (
    <section aria-label={t('blacklist.title')}>
      <WithInfo about={t('blacklist.title')} info={t('blacklist.note')}><h2 className="part">{t('blacklist.title')}</h2></WithInfo>
      <Loading state={state}>
        {b && (
          <>
            <p><span className={`badge ${BADGE[b.state] ?? 'st-unknown'}`}>{t(`blacklist.state.${b.state}`, { defaultValue: b.state_label })}</span>{' '}
              {label.pick(b.reason.en, b.reason.ta)}</p>
            <div className="box list">
              <table aria-label={t('blacklist.title')}>
                <tbody>{rows.map(([k, v]) => <tr key={k}><th scope="row">{t(`blacklist.${k}`)}</th><td>{v}</td></tr>)}</tbody>
              </table>
            </div>
          </>
        )}
      </Loading>
    </section>
  )
}
