// The first page of Complaints: one line per Excel file, newest first, and "All complaints" always as the first line (C74).
// Officers start with the files that still hold work. A file still being read, or stopped, never says "Finished".
import { Fragment } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link, navigate, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { getFiles, type ComplaintFile } from '../worklist'
import { Badge, type Tone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { cx } from '../ui/cx'
import { Icon } from '../ui/Icon'
import { Info } from '../ui/Info'
import { Message } from '../ui/Message'
import { EmptyState, ErrorState, LoadingState } from '../ui/States'
import s from './FileTable.module.css'
import SearchBox from './SearchBox'
import bar from './TopBar.module.css'

export const FILES_STEP = 25
export const FILES_POLL_MS = 5000
const n = (x: number) => x.toLocaleString('en-IN')
export const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
export const tableOf = (file: number | string) => `${href('complaints')}?file=${file}`

/** A long file name breaks after _ or -, not in the middle of a word. */
export function FileName({ name }: { name: string }) {
  return <>{name.split(/(?<=[_-])/).map((part, i) => <Fragment key={i}>{i > 0 && <wbr />}{part}</Fragment>)}</>
}

export const beingRead = (f: ComplaintFile) => ['received', 'queued', 'processing'].includes(f.state) || f.reading > 0

/** What the officer has to know about a file now: one short sentence, and where to go when the file itself needs help. */
export function stateOf(f: ComplaintFile): { tone: Tone; key: string; count?: number; fix?: string } {
  if (f.state === 'mapping_required') {
    return f.layout_known ? { tone: 'warn', key: 'files.send_again', fix: href('intake') }
      : { tone: 'warn', key: 'files.match', fix: `${href('intake')}?match=${f.id}` }
  }
  if (f.state === 'failed') return { tone: 'bad', key: 'files.failed', fix: `${href('intake_batch', { id: f.id })}?tab=rows` }
  if (f.to_decide > 0) return { tone: 'wait', key: 'list.status.to_decide' }
  if (beingRead(f)) return { tone: 'unknown', key: 'files.reading' }
  if (f.complaints === 0) return { tone: 'warn', key: 'files.none_saved', fix: `${href('intake_batch', { id: f.id })}?tab=rows` }
  if (f.to_approve > 0) return { tone: 'unknown', key: 'files.to_approve', count: f.to_approve }
  return { tone: 'ok', key: 'files.finished' }
}

const month = (key: string, lang: string) => {
  const [y, m] = key.split('-').map(Number)
  return new Date(y, m - 1, 1).toLocaleDateString(lang === 'ta' ? 'ta-IN' : 'en-GB', { month: 'short', year: 'numeric' })
}

export default function FileTable({ me }: { me: Me }) {
  const { t, i18n } = useTranslation()
  const { search } = useLocation()
  const officer = me.role !== 'auditor'
  const name = search.get('name') ?? ''
  const at = search.get('month') ?? ''
  const when = /^\d{4}-(0[1-9]|1[0-2])$/.test(at) ? at : ''
  const asked = search.get('list')
  // A search looks through every file: an old file that is finished must be found too. An Auditor has no work left here.
  const show = asked === 'left' || asked === 'all' ? asked : officer && !name && !when ? 'left' : 'all'
  const limit = Math.min(500, Math.max(FILES_STEP, Math.floor(Number(search.get('files'))) || 0))
  const fresh = search.get('new')
  const same = search.get('same')
  const q = useQuery({
    queryKey: ['complaint-files', name, when, show, limit],
    queryFn: () => unwrap(getFiles({ find: name, month: when, show, limit })),
    placeholderData: (prev) => prev,
    refetchInterval: ({ state: { data } }) => (data?.files.some(beingRead) ? FILES_POLL_MS : false),
  })
  const d = q.data
  const none = d?.counts.all === 0 && !name && !when
  const num = (key: string, x: number) => <td className={cx(s.n, x === 0 && s.zero)} data-label={t(key)}>{n(x)}</td>

  return (
    <>
      <div className={bar.line}>
        <h1>{t('list.title')}</h1>
        <Info about={t('list.title')}><p>{t('files.about')}</p></Info>
        {d && !none && (
          <div className="tabs sub" role="group" aria-label={t('list.show')}>
            {(['left', 'all'] as const).map((k) => (
              <button key={k} type="button" aria-pressed={show === k} onClick={() => setSearch({ list: k, files: null }, { push: true })}>{t(`files.show.${k}`)} ({n(d.counts[k])})</button>
            ))}
          </div>
        )}
        {(!d || none) && <span className={bar.grow} />}
        {d && !none && (
          <>
            <SearchBox value={name} label={t('files.search')} onSearch={(x) => setSearch({ name: x, list: null, files: null })} />
            <select className={cx('field', bar.pick)} aria-label={t('files.month')} value={when} onChange={(e) => setSearch({ month: e.target.value || null, list: null, files: null }, { push: true })}>
              <option value="">{t('files.any_month')}</option>
              {(when && !d.months.includes(when) ? [when, ...d.months] : d.months).map((m) => <option key={m} value={m}>{month(m, i18n.language)}</option>)}
            </select>
          </>
        )}
        {officer && <button type="button" className="act" onClick={() => navigate(href('intake'))}><Icon name="plus" /> {t('files.upload')}</button>}
      </div>
      {fresh && <div className={s.note}><Message tone="success">{t('files.received')}</Message></div>}
      {same && /^[0-9]{1,15}$/.test(same) && (
        <div className={s.note}><Message tone="info" action={<Link to={tableOf(same)}>{t('files.open')}</Link>}>{t('files.same')}</Message></div>
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {d && none && <EmptyState title={t(officer ? 'files.empty' : 'files.empty_read')} />}
      {d && !none && (
        <>
          <div className={s.box} aria-busy={q.isPlaceholderData || undefined}>
            <table className={s.table}>
              <caption className="sr-only">{t('files.list')}</caption>
              <thead>
                <tr>
                  <th scope="col" style={{ width: '12%' }}>{t('files.col.date')}</th>
                  <th scope="col">{t('list.col.file')}</th>
                  <th scope="col" className={s.n} style={{ width: '12%' }}>{t('list.title')}</th>
                  <th scope="col" className={s.n} style={{ width: '12%' }}>{t('list.status.to_decide')}</th>
                  <th scope="col" className={s.n} style={{ width: '15%' }}>{t('files.col.high')}</th>
                  <th scope="col" style={{ width: '21%' }}>{t('list.col.status')}</th>
                </tr>
              </thead>
              <tbody>
                <tr className={s.every}>
                  <td />
                  <th scope="row"><Link to={tableOf('all')}>{t('files.all')}</Link></th>
                  {num('list.title', d.all.complaints)}{num('list.status.to_decide', d.all.to_decide)}{num('files.col.high', d.all.high)}
                  <td />
                </tr>
                {d.files.map((f) => {
                  const st = stateOf(f)
                  return (
                    <tr key={f.id} className={cx((String(f.id) === fresh || String(f.id) === same) && s.marked)}>
                      <td className={s.day}>{day(f.uploaded_at)}</td>
                      <th scope="row"><Link to={(officer && st.fix) || tableOf(f.id)}><FileName name={f.file_name} /></Link></th>
                      {num('list.title', f.complaints)}{num('list.status.to_decide', f.to_decide)}{num('files.col.high', f.high)}
                      <td><Badge tone={st.tone}>{t(st.key, { count: st.count, n: n(st.count ?? 0) })}</Badge></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {d.files.length === 0 && <p role="status" className={s.none}>{t(name || when ? 'files.no_match' : 'files.none_left')}</p>}
          </div>
          {d.files.length < d.total && (
            <p className={s.more}>
              <Button onClick={() => setSearch({ files: limit + FILES_STEP })}>{t('files.more')}</Button>
              <span className="small">{t('files.shown', { shown: n(d.files.length), n: n(d.total) })}</span>
            </p>
          )}
        </>
      )}
    </>
  )
}
