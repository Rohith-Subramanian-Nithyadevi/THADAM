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
import { StatusBadge, useLabel, when } from '../components/CaseBits'
import { Badge, type Tone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { AiValue } from '../ui/Provenance'
import { RiskMeter } from '../ui/RiskMeter'
import { ErrorState, LoadingState } from '../ui/States'
import {
  BLACKLISTS, getSites, LEVEL_FILTERS, REVIEWS, SITES_PAGE, SORTS, STATUSES, VISITS, type SiteFilters, type SiteRow,
} from '../websites'
import s from './Website.module.css'

const n = (x: number) => x.toLocaleString('en-US')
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

  const columns: Column<SiteRow>[] = [
    { key: 'risk', header: t('site.col.risk'), cell: (w) => <RiskMeter score={w.score} compact /> },
    {
      key: 'site', header: t('site.col.site'),
      cell: (w) => (
        <>
          <Link to={href('website', { id: w.id })} className="mono">{w.name}</Link>
          {w.addresses > 1 && <div className="small">{t('site.addresses', { count: w.addresses })}</div>}
        </>
      ),
    },
    { key: 'complaints', header: t('site.col.complaints'), align: 'end', cell: (w) => n(w.complaints) },
    {
      key: 'ai', header: t('site.col.ai'), secondary: true,
      cell: (w) => (w.ai_type ? <AiValue>{label.pick(w.ai_type.label_ps ?? w.ai_type.code, w.ai_type.label_ta ?? w.ai_type.code)}</AiValue> : '–'),
    },
    {
      key: 'pay', header: t('site.col.payment'), align: 'end', secondary: true,
      cell: (w) => (w.score?.payment_risk_pct != null ? `${w.score.payment_risk_pct}%` : '–'),
    },
    { key: 'status', header: t('site.col.status'), cell: (w) => <StatusBadge status={w.status} /> },
    {
      key: 'bl', header: t('site.col.blacklist'), secondary: true,
      cell: (w) => <Badge tone={BLACKLIST_TONE[w.blacklist] ?? 'unknown'} family="status">{t(`blacklist.state.${w.blacklist}`, { defaultValue: w.blacklist })}</Badge>,
    },
    {
      key: 'visit', header: t('site.col.visit'), secondary: true,
      cell: (w) => (w.visit.outcome === null
        ? <Badge tone="wait" family="status">{t(w.visit.waiting ? 'site.visit_waiting' : 'site.visit_none')}</Badge>
        : <><Badge tone={visitTone(w.visit.outcome)} family="outcome">{t(`outcome.${w.visit.outcome}`, { defaultValue: w.visit.outcome })}</Badge>
          <div className="small">{when(w.visit.at)}</div></>),
    },
    {
      key: 'review', header: t('site.col.review'),
      cell: (w) => <span className="small">{reviewWords(w.review, t)}</span>,
    },
  ]

  return (
    <div className={s.page}>
      <h1>{t('site.list_title')}</h1>
      <p className="what">{t('site.list_what')}</p>
      <form className={s.filters} role="search" onSubmit={submit} aria-label={t('site.filters')}>
        <div className={s.field}>
          <label htmlFor="ws-find">{t('site.find')}</label>
          <input className="field" id="ws-find" type="search" value={typed} maxLength={200} onChange={(e) => setTyped(e.target.value)} />
        </div>
        {FILTER_KEYS.map((k) => (
          <div key={k} className={s.field}>
            <label htmlFor={`ws-${k}`}>{t(`site.f.${k}`)}</label>
            <select id={`ws-${k}`} className="field" value={search.get(k) ?? ''} onChange={(e) => go({ [k]: e.target.value || null })}>
              <option value="">{t('site.any')}</option>
              {optionsFor(k).map((o) => <option key={o} value={o}>{optionLabel(k, o, t)}</option>)}
            </select>
          </div>
        ))}
        <div className={s.field}>
          <label htmlFor="ws-sort">{t('site.f.sort')}</label>
          <select id="ws-sort" className="field" value={search.get('sort') ?? 'risk'} onChange={(e) => go({ sort: e.target.value === 'risk' ? null : e.target.value })}>
            {SORTS.map((o) => <option key={o} value={o}>{t(`site.sort.${o}`)}</option>)}
          </select>
        </div>
        <div className={s.buttons}>
          <Button type="submit" size="sm">{t('site.find_go')}</Button>
          {anyFilter && (
            <Button kind="text" size="sm" onClick={() => { setTyped(''); setSearch(Object.fromEntries([...FILTER_KEYS, 'find', 'sort', 'offset'].map((k) => [k, null]))) }}>
              {t('site.clear')}
            </Button>
          )}
        </div>
      </form>

      <div className={s.views} aria-label={t('site.views')} role="group">
        <span className="small">{t('site.views')}:</span>
        {views.length === 0 && <span className="small">{t('site.views_none')}</span>}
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
      </div>

      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {q.data && (
        <>
          <p className="small" role="status">{t('site.count', { count: q.data.total })}</p>
          <DataTable caption={t('site.caption')} columns={columns} rows={q.data.websites} rowKey={(w) => w.name}
            busy={q.isFetching} empty={<p className="box body pad">{t(anyFilter ? 'site.empty_filter' : 'site.empty')}</p>} />
          <Pager offset={f.offset ?? 0} limit={SITES_PAGE} shown={q.data.websites.length} total={q.data.total}
            onPage={(o) => setSearch({ offset: o ? String(o) : null })} />
          <p className="small">{t('site.list_note')}</p>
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
    r.to_decide > 0 && t('site.r.to_decide', { count: r.to_decide }),
    r.to_approve > 0 && t('site.r.to_approve', { count: r.to_approve }),
    r.done > 0 && t('site.r.done', { count: r.done }),
  ].filter(Boolean)
  return parts.length ? parts.join(' · ') : '–'
}
