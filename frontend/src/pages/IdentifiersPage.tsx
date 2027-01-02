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
import { Dialog } from '../ui/Dialog'
import { Icon } from '../ui/Icon'
import { EmptyState, ErrorState, LoadingState, QueryView } from '../ui/States'
import { getIds, getSightings, IDS_PAGE, type IdList, type IdRow, type Sighting } from '../websites'
import c from './Complaints.module.css'
import s from './Website.module.css'
import { PageHead } from '../ui/Info'

const n = (x: number) => x.toLocaleString('en-US')
const SORTS = ['complaints', 'newest', 'value'] as const
const WEB = ['url', 'domain']

export default function IdentifiersPage() {
  const { t } = useTranslation()
  const { search } = useLocation()
  // Several kinds at once, as type=url,phone. Anything that is not a kind's name is left out.
  const kinds = [...new Set((search.get('type') ?? '').split(',').filter((k) => /^[a-z_]{1,40}$/.test(k)))].slice(0, 30)
  const type = kinds.join(',')
  const find = search.get('find') ?? ''
  const repeated = search.get('repeated') === '1'
  const sort = (SORTS as readonly string[]).includes(search.get('sort') ?? '') ? search.get('sort')! : 'complaints'
  const offset = Math.max(0, Number(search.get('offset')) || 0)
  const [typed, setTyped] = useState(find)
  const [picking, setPicking] = useState(false)
  const q = useQuery({
    queryKey: ['ids', type, find, repeated, sort, offset],
    queryFn: () => unwrap(getIds({ type: type || undefined, find: find || undefined, repeated, sort, offset })),
    placeholderData: (prev) => prev,
  })
  const go = (values: Record<string, string | null>) => setSearch({ ...values, offset: null })
  const show = (k: string[]) => go({ type: k.join(',') || null })
  const word = (k: string) => t(`indicator.${k}`, { defaultValue: k })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    go({ find: typed.trim() || null })
  }
  const columns: Column<IdRow>[] = [
    {
      key: 'value', header: t('ids.col.value'), width: '36%',
      cell: (i) => (
        <>
          <Link to={href('identifier', { id: i.id })} className="mono wrap">{i.value}</Link>
          {i.display && i.display !== i.value && <div className="small">{t('ids.written_as')} <span className="mono wrap">{i.display}</span></div>}
        </>
      ),
    },
    { key: 'type', header: t('ids.col.type'), width: '16%', cell: (i) => word(i.type) },
    { key: 'complaints', header: t('ids.col.complaints'), align: 'end', width: '13%', cell: (i) => n(i.complaints) },
    { key: 'status', header: t('ids.col.status'), secondary: true, width: '18%', cell: (i) => <StatusBadge status={i.status} /> },
    { key: 'last', header: t('ids.col.last'), secondary: true, width: '17%', cell: (i) => <span className="nw">{when(i.last_seen_at)}</span> },
  ]
  return (
    <div className={s.page}>
      <PageHead title={t('ids.title')} info={[t('ids.what'), t('ids.note')]} />
      <form className={`filters ${s.idFilters}`} role="search" onSubmit={submit}>
        <div className="wide">
          <label htmlFor="ids-find">{t('ids.find')}</label>
          <input className="field" id="ids-find" type="search" value={typed} maxLength={200} onChange={(e) => setTyped(e.target.value)} />
        </div>
        <div>
          <label htmlFor="ids-sort">{t('site.f.sort')}</label>
          <select id="ids-sort" className="field" value={sort} onChange={(e) => go({ sort: e.target.value === 'complaints' ? null : e.target.value })}>
            {SORTS.map((o) => <option key={o} value={o}>{t(`ids.sort.${o}`)}</option>)}
          </select>
        </div>
        <label className={s.check}>
          <input type="checkbox" checked={repeated} onChange={(e) => go({ repeated: e.target.checked ? '1' : null })} /> {t('ids.repeated')}
        </label>
        <div className={s.go}>
          <Button type="submit">{t('site.find_go')}</Button>
          <Button aria-haspopup="dialog" className={kinds.length ? s.on : undefined} disabled={!q.data} onClick={() => setPicking(true)}>
            <Icon name="filter" size={16} />{kinds.length ? t('filter.button_n', { n: kinds.length }) : t('filter.button')}
          </Button>
        </div>
      </form>
      {picking && q.data && (
        <KindCard types={q.data.types} now={kinds} word={word} onClose={() => setPicking(false)} onShow={(k) => { setPicking(false); show(k) }} />
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={8} />}
      {q.data && (
        <>
          <div className={s.countLine}>
            <p className="small" role="status">{t('ids.count', { count: q.data.total })}</p>
            {kinds.length > 0 && (
              <div className={c.inuse} role="group" aria-label={t('filter.in_use')}>
                {kinds.map((k) => (
                  <button key={k} type="button" aria-label={t('filter.remove', { what: word(k) })} onClick={() => show(kinds.filter((x) => x !== k))}>{word(k)}<Icon name="cross" size={12} /></button>
                ))}
              </div>
            )}
          </div>
          <DataTable quiet caption={t('ids.caption')} columns={columns} rows={q.data.indicators} rowKey={(i) => String(i.id)}
            busy={q.isFetching} empty={type || find || repeated ? <p className="box body pad">{t('ids.empty_filter')}</p> : <EmptyState title={t('ids.empty')} />} />
          <Pager offset={offset} limit={IDS_PAGE} shown={q.data.indicators.length} total={q.data.total}
            onPage={(o) => setSearch({ offset: o ? String(o) : null })} />
        </>
      )}
    </div>
  )
}

/** The card behind the Filter button: one check box for each kind, with how many there are. No tick means every kind. */
function KindCard({ types, now, word, onClose, onShow }: {
  types: IdList['types']; now: string[]; word: (k: string) => string; onClose: () => void; onShow: (k: string[]) => void
}) {
  const { t } = useTranslation()
  const [on, setOn] = useState(now)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    onShow(on)
  }
  return (
    <Dialog title={t('ids.types')} onClose={onClose}>
      <form onSubmit={submit}>
        <p className={`small ${s.kindHint}`}>{t('ids.types_hint')}</p>
        <div className={s.kinds}>
          {types.map((x) => (
            <label key={x.type}>
              <input type="checkbox" checked={on.includes(x.type)} onChange={(e) => setOn(e.target.checked ? [...on, x.type] : on.filter((k) => k !== x.type))} />
              <span>{word(x.type)}</span> <span className="small">{n(x.count)}</span>
            </label>
          ))}
        </div>
        <div className={c.end}>
          <button type="submit" className="act">{t('ids.show')}</button>
          {on.length > 0 && <button type="button" className="plain" onClick={() => onShow([])}>{t('filter.clear')}</button>}
        </div>
      </form>
    </Dialog>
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
    { key: 'ack', header: t('ids.s.ack'), width: '26%', cell: (x) => <Link to={href('complaint', { id: x.revision_id })} className="mono">{x.ncrp_ack_no}</Link> },
    { key: 'role', header: t('ids.s.role'), width: '20%', cell: (x) => (x.role ? t(`role_of.${x.role}`, { defaultValue: x.role }) : t('ids.s.not_sure')) },
    { key: 'how', header: t('ids.s.how'), width: '20%', cell: (x) => t(`ci.method.${methodWord(x)}`) },
    {
      key: 'officer', header: t('ids.s.officer'), secondary: true,
      cell: (x) => (x.officer
        ? <Badge tone={x.officer.action === 'reject' ? 'warn' : 'neutral'} family="review">{t(`ids.s.mark.${x.officer.action}`, { defaultValue: x.officer.action })}</Badge>
        : '–'),
    },
    { key: 'at', header: t('ids.s.at'), secondary: true, width: '17%', cell: (x) => when(x.found_at) },
  ]
  return (
    <div className={s.page}>
      <p className="back"><Link to={href('identifiers')}>{t('nav.identifiers')}</Link></p>
      <QueryView query={q} lines={6}>
        {(d) => (
          <>
            <PageHead title={d.indicator.value} info={[t('ids.s.note')]} />
            {d.indicator.display && d.indicator.display !== d.indicator.value && (
              <p className="small">{t('ids.written_as')} <span className="mono wrap">{d.indicator.display}</span></p>
            )}
            <p className="what">
              {t(`indicator.${d.indicator.type}`, { defaultValue: d.indicator.type })}, {t('ids.s.count', { count: d.total })}
              {WEB.includes(d.indicator.type) && <>. <Link to={href('website', { id: d.indicator.id })}>{t('site.open_profile')}</Link></>}
            </p>
            <DataTable quiet caption={t('ids.s.caption')} columns={columns} rows={d.sightings} rowKey={(x) => String(x.id)}
              busy={q.isFetching} empty={<p className="box body pad">{t('ids.s.none')}</p>} />
            <Pager offset={offset} limit={IDS_PAGE} shown={d.sightings.length} total={d.total}
              onPage={(o) => setSearch({ offset: o ? String(o) : null })} />
          </>
        )}
      </QueryView>
    </div>
  )
}
