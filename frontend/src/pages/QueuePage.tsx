// F15 Triage queue: which websites need a person now, highest risk first (wireframe 03).
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { exportUrl, getQueue, QUEUE_PAGE, type Queue, type QueueFilter } from '../cases'
import { LevelBadge, StatusBadge, useLabel, when } from '../components/CaseBits'

const STEPS = ['to_decide', 'to_approve', 'done', 'all'] as const
const LEVELS = ['critical', 'high', 'medium', 'low', 'not_scored'] as const
export const START: QueueFilter = { step: 'to_decide', level: '', find: '', sort: 'risk', offset: 0 }

export default function QueuePage({ filter, onFilter, onOpen, onSessionEnded }: {
  filter: QueueFilter // kept by the app, so going back from a case shows the same list
  onFilter: (f: QueueFilter) => void
  onOpen: (recordId: number) => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const [queue, setQueue] = useState<Queue | null>(null)
  const [failed, setFailed] = useState(false)
  const [loading, setLoading] = useState(true)
  const [find, setFind] = useState(filter.find)

  const load = useCallback(async () => {
    setLoading(true)
    const r = await getQueue(filter)
    if (r.kind === 'signed_out') return onSessionEnded()
    setLoading(false)
    setFailed(r.kind !== 'ok')
    setQueue(r.kind === 'ok' ? r.value : null)
  }, [filter, onSessionEnded])

  useEffect(() => { void load() }, [load])

  const change = (c: Partial<QueueFilter>) => onFilter({ ...filter, offset: 0, ...c })
  const search = (e: FormEvent) => {
    e.preventDefault()
    change({ find })
  }

  return (
    <div className="queue">
      <h1>{t('queue.title')}</h1>
      <p className="what">{t('queue.what')}</p>
      <p className="next">{t('queue.next')}</p>

      <div className="tabs" role="group" aria-label={t('queue.steps')}>
        {STEPS.map((s) => (
          <button key={s} type="button" aria-pressed={filter.step === s} onClick={() => change({ step: s })}>
            {t(`queue.step.${s}`)}{queue ? ` (${queue.counts[s].toLocaleString('en-US')})` : ''}
          </button>
        ))}
      </div>
      <form className="filters" onSubmit={search}>
        <div>
          <label htmlFor="q-find">{t('queue.find')}</label>
          <input id="q-find" className="field" value={find} maxLength={200} onChange={(e) => setFind(e.target.value)} />
        </div>
        <div>
          <label htmlFor="q-level">{t('queue.level')}</label>
          <select id="q-level" className="field" value={filter.level}
            onChange={(e) => change({ level: e.target.value as QueueFilter['level'] })}>
            <option value="">{t('queue.any_level')}</option>
            {LEVELS.map((l) => <option key={l} value={l}>{l === 'not_scored' ? t('risk.none_filter') : t(`risk.level.${l}`)}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="q-sort">{t('queue.sort')}</label>
          <select id="q-sort" className="field" value={filter.sort}
            onChange={(e) => change({ sort: e.target.value as QueueFilter['sort'] })}>
            {(['risk', 'newest', 'oldest'] as const).map((s) => <option key={s} value={s}>{t(`queue.sorts.${s}`)}</option>)}
          </select>
        </div>
        <button type="submit" className="act">{t('queue.search')}</button>
      </form>

      {loading && !queue && <p className="small" role="status">{t('queue.loading')}</p>}
      {failed && (
        <p className="err" role="alert">{t('queue.load_failed')}{' '}
          <button type="button" className="linkish" onClick={() => void load()}>{t('queue.again')}</button>
        </p>
      )}
      {queue && (
        <div className="box list">
          {queue.records.length === 0
            ? <p className="body">{t(filter.level || filter.find ? 'queue.none_match' : `queue.empty.${filter.step}`)}</p>
            : (
              <table aria-label={t('queue.title')}>
                <thead>
                  <tr>
                    <th scope="col">{t('queue.col_risk')}</th>
                    <th scope="col">{t('queue.col_site')}</th>
                    <th scope="col">{t('queue.col_status')}</th>
                    <th scope="col">{t('queue.col_review')}</th>
                    <th scope="col"><span className="sr-only">{t('intake.col_actions')}</span></th>
                  </tr>
                </thead>
                <tbody>
                  {queue.records.map((r) => (
                    <tr key={r.id}>
                      <td className="nw">
                        <LevelBadge score={r.score} />
                        {r.score && r.score.red_flag_pct !== null && (
                          <div className="small">
                            {t('queue.pct', { pct: r.score.pct_label, cov: r.score.coverage_pct ?? '0' })}
                          </div>
                        )}
                      </td>
                      <td>
                        <span className="mono wrap">{r.website.value}</span>
                        <div className="small">{r.ncrp_ack_no} · {when(r.created_at)}</div>
                      </td>
                      <td><StatusBadge status={r.status} /></td>
                      <td>
                        {t(`case.state.${r.state}`)}
                        {r.website_type && <div className="small">{label.type(r.website_type)}</div>}
                        {r.returned && <div className="small bad">{t('queue.returned')}</div>}
                      </td>
                      <td className="nw">
                        <a href={`/case/${r.id}`} aria-label={t('queue.open_one', { site: r.website.value })}
                          onClick={(e) => { e.preventDefault(); onOpen(r.id) }}>{t('queue.open')}</a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
        </div>
      )}
      {queue && (filter.offset > 0 || queue.records.length === QUEUE_PAGE) && (
        <div className="pager">
          {filter.offset > 0 && <button type="button" className="plain"
            onClick={() => change({ offset: Math.max(0, filter.offset - QUEUE_PAGE) })}>{t('queue.prev')}</button>}
          {queue.records.length === QUEUE_PAGE && <button type="button" className="plain"
            onClick={() => change({ offset: filter.offset + QUEUE_PAGE })}>{t('queue.more')}</button>}
        </div>
      )}
      {queue && queue.counts[filter.step] > 0 && (
        <p className="small">{t('queue.export')}{' '}
          <a href={exportUrl('csv', filter)} download>{t('output.csv')}</a>{' · '}
          <a href={exportUrl('xlsx', filter)} download>{t('output.xlsx')}</a>
          {queue.counts[filter.step] > 2000 && <> {t('queue.export_limit')}</>}</p>
      )}
      <p className="small">{t('queue.note')}</p>
    </div>
  )
}
