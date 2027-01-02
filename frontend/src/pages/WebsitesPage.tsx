// Stage 5 (DECISIONS C57, Stage 2 design W5): one row per website (registrable domain), its addresses grouped under it.
// Filters, sort and page live in the address bar, so Back and bookmarks work; the server filters, sorts and pages.
// Saved views are named filters kept in this browser only (no case data in them).
// Every number is from stored results: no score is "Not scored yet", never Low; a blacklist hit is a lead, not proof.
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { useQuery } from '@tanstack/react-query'
import { unwrap } from '../api/query'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { LevelBadge, StatusBadge, useLabel } from '../components/CaseBits'
import type { Tone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { EmptyState, ErrorState, LoadingState } from '../ui/States'
import {
  BLACKLISTS, getSites, LEVEL_FILTERS, REVIEWS, SITES_PAGE, SORTS, STATUSES, VISITS, type SiteFilters, type SiteRow,
} from '../websites'
import s from './Website.module.css'
import { PageHead } from '../ui/Info'

const n = (x: number) => x.toLocaleString('en-IN')
const FILTER_KEYS = ['level', 'status', 'blacklist', 'visit', 'review', 'watching'] as const
const VIEWS_KEY = 'thadam.views.websites'

export const BLACKLIST_TONE: Record<string, Tone> = {
  confirmed_blacklisted: 'bad', reported: 'warn', suspected: 'warn', not_found: 'neutral', unknown: 'unknown',
}

export function visitTone(outcome: string | null): Tone {
  if (outcome === null) return 'wait'
  if (outcome === 'success') return 'ok'
  if (outcome === 'not_attempted_offline' || outcome === 'skipped_allow_listed') return 'neutral'
  return 'warn'
}

type View = { name: string; query: string }
function readViews(): View[] {
  try {
    const v = JSON.parse(localStorage.getItem(VIEWS_KEY) ?? '[]')
    return Array.isArray(v) ? v.filter((x) => x && typeof x.name === 'string' && typeof x.query === 'string').slice(0, 20) : []
  } catch {
    return []
  }
}

export default function WebsitesPage() {
  const { t } = useTranslation()
  const label = useLabel()
  const { search } = useLocation()
  const f: SiteFilters = {
    find: search.get('find') ?? undefined,
    ...Object.fromEntries(FILTER_KEYS.map((k) => [k, search.get(k) ?? undefined])),
    sort: search.get('sort') ?? undefined,
    offset: Math.max(0, Number(search.get('offset')) || 0),
  }
  const [typed, setTyped] = useState(f.find ?? '')
  const [views, setViews] = useState<View[]>(readViews)
  const [naming, setNaming] = useState<string | null>(null)
  const q = useQuery({ queryKey: ['websites', f], queryFn: () => unwrap(getSites(f)), placeholderData: (prev) => prev })

  const go = (values: Record<string, string | null>) => setSearch({ ...values, offset: null })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    go({ find: typed.trim() || null })
  }
  const current = new URLSearchParams([...search.entries()].filter(([k]) => k !== 'offset')).toString()
  const keep = (next: View[]) => {
    setViews(next)
    try { localStorage.setItem(VIEWS_KEY, JSON.stringify(next)) } catch { /* storage full or blocked: the view is not kept */ }
  }
  const saveView = (e: FormEvent) => {
    e.preventDefault()
    const name = (naming ?? '').trim().slice(0, 40)
    if (!name) return
    keep([...views.filter((v) => v.name !== name), { name, query: current }])
    setNaming(null)
  }
  const anyFilter = FILTER_KEYS.some((k) => search.get(k)) || !!f.find

  // Six columns, one fact each. Payment risk and the last visit are on the website's own page (and still filter here).
  const columns: Column<SiteRow>[] = [
    {
      key: 'site', header: t('site.col.site'), width: '25%',
      cell: (w) => (
        <>
          <Link to={href('website', { id: w.id })}>{w.name}</Link>
          {w.addresses > 1 && <div className="small">{t('site.addresses', { count: w.addresses })}</div>}
        </>
      ),
    },
    { key: 'risk', header: t('site.col.risk'), width: '11%', cell: (w) => <LevelBadge score={w.score} /> },
    {
      key: 'ai', header: t('site.col.ai'), secondary: true, width: '20%',
      cell: (w) => (w.ai_type ? label.pick(w.ai_type.label_ps ?? w.ai_type.code, w.ai_type.label_ta ?? w.ai_type.code) : '–'),
    },
    {
      key: 'status', header: t('site.col.status'), width: '16%',
      cell: (w) => (
        <>
          <StatusBadge status={w.status} />
          {/* The blacklist answer is added only when the label does not already say it. Unknown is always said. */}
          {!(w.status === 'blacklisted' && w.blacklist === 'confirmed_blacklisted') && (
            <div className="small">{t('site.bl_line', { state: t(`blacklist.state.${w.blacklist}`, { defaultValue: w.blacklist }) })}</div>
          )}
        </>
      ),
    },
    { key: 'complaints', header: t('site.col.complaints'), align: 'end', width: '11%', cell: (w) => n(w.complaints) },
    { key: 'review', header: t('site.col.review'), secondary: true, width: '17%', cell: (w) => reviewWords(w.review, t) },
  ]
  const more = (['blacklist', 'visit', 'review', 'watching'] as const)
  const select = (k: (typeof FILTER_KEYS)[number]) => (
    <div key={k}>
      <label htmlFor={`ws-${k}`}>{t(`site.f.${k}`)}</label>
      <select id={`ws-${k}`} className="field" value={search.get(k) ?? ''} onChange={(e) => go({ [k]: e.target.value || null })}>
        <option value="">{t('site.any')}</option>
        {optionsFor(k).map((o) => <option key={o} value={o}>{optionLabel(k, o, t)}</option>)}
      </select>
    </div>
  )

  return (
    <div className={s.page}>
      <PageHead title={t('site.list_title')} info={[t('site.list_what'), t('site.list_note')]} />
      <form className={`filters ${s.siteFilters}`} role="search" onSubmit={submit} aria-label={t('site.filters')}>
        <div className="wide">
          <label htmlFor="ws-find">{t('site.find')}</label>
          <input className="field" id="ws-find" type="search" value={typed} maxLength={200} onChange={(e) => setTyped(e.target.value)} />
        </div>
        {select('level')}
        {select('status')}
        <div>
          <label htmlFor="ws-sort">{t('site.f.sort')}</label>
          <select id="ws-sort" className="field" value={search.get('sort') ?? 'risk'} onChange={(e) => go({ sort: e.target.value === 'risk' ? null : e.target.value })}>
            {SORTS.map((o) => <option key={o} value={o}>{t(`site.sort.${o}`)}</option>)}
          </select>
        </div>
        <button type="submit" className="act">{t('site.find_go')}</button>
        <details className="more" open={more.some((k) => search.get(k)) || undefined}>
          <summary>{t('site.more')}</summary>
          <div className="filters">{more.map(select)}</div>
        </details>
        {q.data && <p className={`small ${s.count}`} role="status">{t('site.count', { count: q.data.total })}</p>}
      </form>

      {(anyFilter || views.length > 0) && <div className={s.views} aria-label={t('site.views')} role="group">
        {views.length > 0 && <span className="small">{t('site.views')}:</span>}
        {views.map((v) => (
          <span key={v.name} className={s.view}>
            <Link to={`${href('websites')}${v.query ? `?${v.query}` : ''}`} aria-current={v.query === current ? 'true' : undefined}>{v.name}</Link>
            <button type="button" className={s.x} aria-label={t('site.view_delete', { name: v.name })}
              onClick={() => keep(views.filter((x) => x.name !== v.name))}>×</button>
          </span>
        ))}
        {naming === null
          ? <Button kind="text" size="sm" onClick={() => setNaming('')}>{t('site.view_save')}</Button>
          : (
            <form className={s.inline} onSubmit={saveView}>
              <label htmlFor="ws-view" className="sr-only">{t('site.view_name')}</label>
              <input id="ws-view" className="field" value={naming} maxLength={40} placeholder={t('site.view_name')} onChange={(e) => setNaming(e.target.value)} />
              <Button type="submit" size="sm">{t('ci.save')}</Button>
              <Button kind="text" size="sm" onClick={() => setNaming(null)}>{t('ci.cancel')}</Button>
            </form>
          )}
        {anyFilter && (
          <Button kind="text" size="sm" onClick={() => { setTyped(''); setSearch(Object.fromEntries([...FILTER_KEYS, 'find', 'sort', 'offset'].map((k) => [k, null]))) }}>
            {t('site.clear')}
          </Button>
        )}
      </div>}

      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {q.data && (
        <>
          <DataTable quiet caption={t('site.caption')} columns={columns} rows={q.data.websites} rowKey={(w) => w.name}
            busy={q.isFetching} empty={anyFilter ? <p className="box body pad">{t('site.empty_filter')}</p> : <EmptyState title={t('site.empty')} />} />
          <Pager offset={f.offset ?? 0} limit={SITES_PAGE} shown={q.data.websites.length} total={q.data.total}
            onPage={(o) => setSearch({ offset: o ? String(o) : null })} />
        </>
      )}
    </div>
  )
}

function optionsFor(k: (typeof FILTER_KEYS)[number]): readonly string[] {
  switch (k) {
    case 'level': return LEVEL_FILTERS
    case 'status': return STATUSES
    case 'blacklist': return BLACKLISTS
    case 'visit': return VISITS
    case 'review': return REVIEWS
    case 'watching': return ['true', 'false']
  }
}

function optionLabel(k: string, o: string, t: TFunction): string {
  if (k === 'level') return o === 'not_scored' ? t('risk.none_filter') : t(`risk.level.${o}`)
  if (k === 'status') return t(`status_label.${o}`)
  if (k === 'blacklist') return t(`blacklist.state.${o}`)
  if (k === 'visit') return o === 'none' ? t('site.visit_none') : o === 'waiting' ? t('site.visit_waiting') : t(`outcome.${o}`)
  if (k === 'review') return t(`site.review.${o}`)
  return t(o === 'true' ? 'site.watch_yes' : 'site.watch_no')
}

export function reviewWords(r: { to_decide: number; to_approve: number; done: number }, t: TFunction): string {
  const parts = [
    r.to_decide > 0 && t('site.r.to_decide', { count: r.to_decide, n: n(r.to_decide) }),
    r.to_approve > 0 && t('site.r.to_approve', { count: r.to_approve, n: n(r.to_approve) }),
    r.done > 0 && t('site.r.done', { count: r.done, n: n(r.done) }),
  ].filter(Boolean)
  return parts.length ? parts.join(', ') : '–'
}
