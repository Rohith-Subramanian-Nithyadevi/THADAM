// Stage 5 (DECISIONS C57, Stage 2 screen S8): every identifier THADAM extracted, with how many complaints named it,
// and for one identifier every place it was found (complaint, field, method, the officer's mark). PS (b) and (c):
// "repeated" identifiers are the ones in more than one complaint. Values are shown as text, never as links.
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { unwrap } from '../api/query'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { StatusBadge, when } from '../components/CaseBits'
import { Badge } from '../ui/Badge'
import { Button } from '../ui/Button'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { ErrorState, LoadingState, QueryView } from '../ui/States'
import { getIds, getSightings, IDS_PAGE, type IdRow, type Sighting } from '../websites'
import s from './Website.module.css'

const n = (x: number) => x.toLocaleString('en-US')
const SORTS = ['complaints', 'newest', 'value'] as const
const WEB = ['url', 'domain']

export default function IdentifiersPage() {
  const { t } = useTranslation()
  const { search } = useLocation()
  const type = search.get('type') ?? ''
  const find = search.get('find') ?? ''
  const repeated = search.get('repeated') === '1'
  const sort = (SORTS as readonly string[]).includes(search.get('sort') ?? '') ? search.get('sort')! : 'complaints'
  const offset = Math.max(0, Number(search.get('offset')) || 0)
  const [typed, setTyped] = useState(find)
  const q = useQuery({
    queryKey: ['ids', type, find, repeated, sort, offset],
    queryFn: () => unwrap(getIds({ type: type || undefined, find: find || undefined, repeated, sort, offset })),
    placeholderData: (prev) => prev,
  })
  const go = (values: Record<string, string | null>) => setSearch({ ...values, offset: null })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    go({ find: typed.trim() || null })
  }
  const columns: Column<IdRow>[] = [
    {
      key: 'value', header: t('ids.col.value'),
      cell: (i) => (
        <>
          <Link to={href('identifier', { id: i.id })} className="mono wrap">{i.value}</Link>
          {i.display && i.display !== i.value && <div className="small">{t('ids.written_as')} <span className="mono wrap">{i.display}</span></div>}
        </>
      ),
    },
    { key: 'type', header: t('ids.col.type'), cell: (i) => t(`indicator.${i.type}`, { defaultValue: i.type }) },
    { key: 'complaints', header: t('ids.col.complaints'), align: 'end', cell: (i) => (i.complaints > 1 ? <b>{n(i.complaints)}</b> : n(i.complaints)) },
    { key: 'sightings', header: t('ids.col.sightings'), align: 'end', secondary: true, cell: (i) => n(i.sightings) },
    { key: 'status', header: t('ids.col.status'), secondary: true, cell: (i) => <StatusBadge status={i.status} /> },
    { key: 'last', header: t('ids.col.last'), secondary: true, cell: (i) => when(i.last_seen_at) },
  ]
  return (
    <div className={s.page}>
      <h1>{t('ids.title')}</h1>
      <p className="what">{t('ids.what')}</p>
      {q.data && (
        <div className={`tabs sub ${s.typeChips}`} role="group" aria-label={t('ids.types')}>
          <button type="button" aria-pressed={!type} onClick={() => go({ type: null })}>{t('ids.all')}</button>
          {q.data.types.map((x) => (
            <button key={x.type} type="button" aria-pressed={type === x.type} onClick={() => go({ type: x.type })}>
              {t(`indicator.${x.type}`, { defaultValue: x.type })} ({n(x.count)})
            </button>
          ))}
        </div>
      )}
      <form className={s.filters} role="search" onSubmit={submit}>
        <div className={s.field}>
          <label htmlFor="ids-find">{t('ids.find')}</label>
          <input className="field" id="ids-find" type="search" value={typed} maxLength={200} onChange={(e) => setTyped(e.target.value)} />
        </div>
        <div className={s.field}>
          <label htmlFor="ids-sort">{t('site.f.sort')}</label>
          <select id="ids-sort" className="field" value={sort} onChange={(e) => go({ sort: e.target.value === 'complaints' ? null : e.target.value })}>
            {SORTS.map((o) => <option key={o} value={o}>{t(`ids.sort.${o}`)}</option>)}
          </select>
        </div>
        <label className={s.check}>
          <input type="checkbox" checked={repeated} onChange={(e) => go({ repeated: e.target.checked ? '1' : null })} /> {t('ids.repeated')}
        </label>
        <div className={s.buttons}><Button type="submit" size="sm">{t('site.find_go')}</Button></div>
      </form>
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {q.data && (
        <>
          <p className="small" role="status">{t('ids.count', { count: q.data.total })}</p>
          <DataTable caption={t('ids.caption')} columns={columns} rows={q.data.indicators} rowKey={(i) => String(i.id)}
            busy={q.isFetching} empty={<p className="box body pad">{t(type || find || repeated ? 'ids.empty_filter' : 'ids.empty')}</p>} />
          <Pager offset={offset} limit={IDS_PAGE} shown={q.data.indicators.length} total={q.data.total}
            onPage={(o) => setSearch({ offset: o ? String(o) : null })} />
          <p className="small">{t('ids.note')}</p>
        </>
      )}
    </div>
  )
}

function methodWord(x: Sighting): string {
  if (x.extractor === 'analyst') return 'officer'
  if (x.extractor === 'structured_field') return 'form'
  if (x.extractor === 'llm') return 'text_model'
  return x.source_field === 'narrative' ? 'text_rules' : 'form'
}

export function IdentifierPage({ id }: { id: number }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const offset = Math.max(0, Number(search.get('offset')) || 0)
  const q = useQuery({ queryKey: ['sightings', id, offset], queryFn: () => unwrap(getSightings(id, offset)), placeholderData: (prev) => prev })
  const columns: Column<Sighting>[] = [
    { key: 'ack', header: t('ids.s.ack'), cell: (x) => <Link to={href('complaint', { id: x.revision_id })} className="mono">{x.ncrp_ack_no}</Link> },
    { key: 'where', header: t('ids.s.where'), cell: (x) => (x.source_field === 'narrative' ? t('ids.s.in_text') : <span className="mono small">{x.source_field}</span>) },
    { key: 'how', header: t('ids.s.how'), cell: (x) => t(`ci.method.${methodWord(x)}`) },
    { key: 'role', header: t('ids.s.role'), secondary: true, cell: (x) => (x.role ? t(`role_of.${x.role}`, { defaultValue: x.role }) : '–') },
    {
      key: 'officer', header: t('ids.s.officer'), secondary: true,
      cell: (x) => (x.officer
        ? <Badge tone={x.officer.action === 'reject' ? 'warn' : 'neutral'} family="review">{t(`ids.s.mark.${x.officer.action}`, { defaultValue: x.officer.action })}</Badge>
        : '–'),
    },
    { key: 'at', header: t('ids.s.at'), secondary: true, cell: (x) => when(x.found_at) },
  ]
  return (
    <div className={s.page}>
      <div role="navigation" aria-label={t('ci.crumbs')} className={s.crumbs}>
        <Link to={href('identifiers')}>{t('nav.identifiers')}</Link>
        <span aria-hidden="true"> › </span>
        <span aria-current="page" className="mono">{q.data?.indicator.value ?? `#${id}`}</span>
      </div>
      <QueryView query={q} lines={6}>
        {(d) => (
          <>
            <h1 className="mono wrap">{d.indicator.value}</h1>
            {d.indicator.display && d.indicator.display !== d.indicator.value && (
              <p className="small">{t('ids.written_as')} <span className="mono wrap">{d.indicator.display}</span></p>
            )}
            <p className="what">
              {t(`indicator.${d.indicator.type}`, { defaultValue: d.indicator.type })} · {t('ids.s.count', { count: d.total })}
              {WEB.includes(d.indicator.type) && <> · <Link to={href('website', { id: d.indicator.id })}>{t('site.open_profile')}</Link></>}
            </p>
            <DataTable caption={t('ids.s.caption')} columns={columns} rows={d.sightings} rowKey={(x) => String(x.id)}
              busy={q.isFetching} empty={<p className="box body pad">{t('ids.s.none')}</p>} />
            <Pager offset={offset} limit={IDS_PAGE} shown={d.sightings.length} total={d.total}
              onPage={(o) => setSearch({ offset: o ? String(o) : null })} />
            <p className="small">{t('ids.s.note')}</p>
          </>
        )}
      </QueryView>
    </div>
  )
}
