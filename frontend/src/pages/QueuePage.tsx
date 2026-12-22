// F15 Triage queue, Stage 6 (Stage 2 design S10/W10): which websites need a person now, highest risk first.
// The list, its tab, filters and page live in the address bar, so Back, reload and a shared link show the same list,
// and the case view can step through the same list (J / K). "Returned" and "Further examination" are parts of
// "To decide" that the server lists on their own (B14). J and K move between rows; Enter opens the case.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { ApiError, unwrap } from '../api/query'
import { navigate, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { exportUrl, getQueue, QUEUE_PAGE, QUEUE_STEPS, type QueueFilter, type QueueStep } from '../cases'
import { LevelBadge, StatusBadge, useLabel, when } from '../components/CaseBits'

const LEVELS = ['critical', 'high', 'medium', 'low', 'not_scored'] as const
const SORTS = ['risk', 'newest', 'oldest'] as const
export const START: QueueFilter = { step: 'to_decide', level: '', find: '', sort: 'risk', offset: 0, batch: '' }

/** The queue filter written in an address's query (`?step=…&level=…`); anything not understood is left out. */
export function filterOf(search: URLSearchParams): QueueFilter {
  const step = search.get('step') as QueueStep | null
  const level = search.get('level') as QueueFilter['level'] | null
  const sort = search.get('sort') as QueueFilter['sort'] | null
  const batch = search.get('batch') ?? ''
  return {
    step: step && QUEUE_STEPS.includes(step) ? step : 'to_decide',
    level: level && (LEVELS as readonly string[]).includes(level) ? level : '',
    find: (search.get('find') ?? '').slice(0, 200),
    sort: sort && (SORTS as readonly string[]).includes(sort) ? sort : 'risk',
    offset: Math.max(0, Math.floor(Number(search.get('offset')) || 0)),
    batch: /^\d{1,12}$/.test(batch) ? batch : '',
  }
}

/** The same filter as an address query, leaving out what is at its default. */
export function searchOf(f: QueueFilter): string {
  const p = new URLSearchParams()
  if (f.step !== 'to_decide') p.set('step', f.step)
  if (f.level) p.set('level', f.level)
  if (f.find.trim()) p.set('find', f.find.trim())
  if (f.sort !== 'risk') p.set('sort', f.sort)
  if (f.batch) p.set('batch', f.batch)
  if (f.offset) p.set('offset', String(f.offset))
  return p.toString()
}

/** One list for the queue screen and the case view's Previous / Next: the same question is asked once. */
export function useQueue(filter: QueueFilter, enabled = true) {
  return useQuery({ queryKey: ['queue', filter], queryFn: () => unwrap(getQueue(filter)), enabled, placeholderData: (p) => p })
}

/** The case numbers of one more page of the list, for the case view at the edge of a page. Empty until they are here. */
export function useQueuePage(filter: QueueFilter, enabled: boolean): number[] {
  const q = useQuery({ queryKey: ['queue', filter], queryFn: () => unwrap(getQueue(filter)), enabled })
  return enabled ? q.data?.records.map((r) => r.id) ?? [] : []
}

const typing = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'SELECT', 'TEXTAREA'].includes(t.tagName))

export default function QueuePage() {
  const { t } = useTranslation()
  const label = useLabel()
  const { search } = useLocation()
  const filter = filterOf(search)
  const q = useQueue(filter)
  const queue = q.data ?? null
  const [find, setFind] = useState(filter.find)
  const [batch, setBatch] = useState(filter.batch ?? '')
  const table = useRef<HTMLTableElement>(null)

  const change = (c: Partial<QueueFilter>) => {
    const n = { ...filter, offset: 0, ...c }
    setSearch({
      step: n.step === 'to_decide' ? null : n.step, level: n.level || null, find: n.find.trim() || null,
      sort: n.sort === 'risk' ? null : n.sort, batch: n.batch || null, offset: n.offset ? String(n.offset) : null,
    }, { push: true })
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    change({ find, batch: /^\d{1,12}$/.test(batch.trim()) ? batch.trim() : '' })
  }

  // J / K move between rows (Gmail order: J is the next one down). Never while typing in a field.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return
      const k = e.key.toLowerCase()
      if (k !== 'j' && k !== 'k') return
      const links = [...(table.current?.querySelectorAll<HTMLAnchorElement>('a[data-case]') ?? [])]
      if (links.length === 0) return
      e.preventDefault()
      const at = links.indexOf(document.activeElement as HTMLAnchorElement)
      const next = at < 0 ? 0 : Math.min(links.length - 1, Math.max(0, at + (k === 'j' ? 1 : -1)))
      links[next].focus()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const anyFilter = !!(filter.level || filter.find || filter.batch)
  const count = (s: QueueStep) => queue?.counts[s as keyof typeof queue.counts]
  return (
    <div className="queue">
      <h1>{t('queue.title')}</h1>
      <p className="what">{t('queue.what')}</p>
      <p className="next">{t('queue.next')}</p>

      <div className="tabs" role="group" aria-label={t('queue.steps')}>
        {QUEUE_STEPS.map((s) => {
          const n = count(s)
          return (
            <button key={s} type="button" aria-pressed={filter.step === s} onClick={() => change({ step: s })}>
              {t(`queue.step.${s}`)}{typeof n === 'number' ? ` (${n.toLocaleString('en-US')})` : ''}
            </button>
          )
        })}
      </div>
      <form className="filters" onSubmit={submit}>
        <div>
          <label htmlFor="q-find">{t('queue.find')}</label>
          <input id="q-find" className="field" value={find} maxLength={200} onChange={(e) => setFind(e.target.value)} />
        </div>
        <div>
          <label htmlFor="q-batch">{t('queue.batch')}</label>
          <input id="q-batch" className="field" inputMode="numeric" pattern="[0-9]*" value={batch} maxLength={12}
            onChange={(e) => setBatch(e.target.value.replace(/\D/g, ''))} />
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
            {SORTS.map((s) => <option key={s} value={s}>{t(`queue.sorts.${s}`)}</option>)}
          </select>
        </div>
        <button type="submit" className="act">{t('queue.search')}</button>
        {anyFilter && (
          <button type="button" className="plain" onClick={() => { setFind(''); setBatch(''); change({ level: '', find: '', batch: '' }) }}>
            {t('queue.clear')}
          </button>
        )}
      </form>
      {filter.batch && <p className="small">{t('queue.batch_on', { id: filter.batch })}</p>}

      {q.isPending && <p className="small" role="status">{t('queue.loading')}</p>}
      {q.isError && <QueueError error={q.error} onRetry={() => void q.refetch()} />}
      {queue && !q.isError && (
        <div className="box list">
          {queue.records.length === 0
            ? <p className="body">{t(anyFilter ? 'queue.none_match' : `queue.empty.${filter.step}`)}</p>
            : (
              <table ref={table} aria-label={t('queue.title')} aria-busy={q.isFetching || undefined}>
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
                        <div className="small">{r.ncrp_ack_no} · {t('queue.file', { id: r.batch_id })} · {when(r.created_at)}</div>
                      </td>
                      <td><StatusBadge status={r.status} /></td>
                      <td>
                        {t(`case.state.${r.state}`)}
                        {r.website_type && <div className="small">{label.type(r.website_type)}</div>}
                        {r.returned && <div className="small bad">{t('queue.returned')}</div>}
                      </td>
                      <td className="nw">
                        <a href={href('case', { id: r.id })} data-case={r.id} aria-label={t('queue.open_one', { site: r.website.value })}
                          onClick={(e) => { e.preventDefault(); navigate(href('case', { id: r.id })) }}>{t('queue.open')}</a>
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
      {queue && (count(filter.step) ?? 0) > 0 && (
        <p className="small">{t('queue.export')}{' '}
          <a href={exportUrl('csv', filter)} download>{t('output.csv')}</a>{' · '}
          <a href={exportUrl('xlsx', filter)} download>{t('output.xlsx')}</a>
          {(count(filter.step) ?? 0) > 2000 && <> {t('queue.export_limit')}</>}</p>
      )}
      <p className="small">{t('queue.keys')}</p>
      <p className="small">{t('queue.note')}</p>
    </div>
  )
}

function QueueError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useTranslation()
  // A refused or broken answer is "the queue could not be loaded", never an empty queue. Signed out: the app takes over.
  if (error instanceof ApiError && error.kind === 'signed_out') return null
  return (
    <p className="err" role="alert">{t('queue.load_failed')}{' '}
      <button type="button" className="linkish" onClick={onRetry}>{t('queue.again')}</button>
    </p>
  )
}
