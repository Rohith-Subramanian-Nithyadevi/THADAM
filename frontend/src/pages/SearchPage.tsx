// Stage 7 (Stage 2 design §3, G14; DECISIONS C59): the global search results (B8). The text is in the address
// (/search?q=…) so Back and a shared link show the same results. Each group says how many it found and shows the
// first five; website addresses are text inside THADAM links, never links to the site itself.
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { unwrap } from '../api/query'
import { Link, useLocation } from '../app/router'
import { href } from '../app/routes'
import { SEARCH_GROUPS, SEARCH_MIN, searchAll, type SearchResult } from '../today'
import { QueryView } from '../ui/States'
import s from './Today.module.css'

export default function SearchPage() {
  const { t } = useTranslation()
  const { search } = useLocation()
  const text = (search.get('q') ?? '').trim().slice(0, 200)
  const ok = text.length >= SEARCH_MIN
  const res = useQuery({ queryKey: ['search', text], queryFn: () => unwrap(searchAll(text)), enabled: ok })
  return (
    <div className={s.page}>
      <h1>{t('search.title')}</h1>
      {!ok ? <p>{t('search.too_short', { n: SEARCH_MIN })}</p> : (
        <>
          <p className="what">{t('search.for', { q: text })}</p>
          <QueryView query={res} lines={5}>
            {(r: SearchResult) => {
              const found = SEARCH_GROUPS.reduce((n, g) => n + r.groups[g].total, 0)
              if (found === 0) return <p>{t('search.none')}</p>
              return (
                <div className={s.groups}>
                  {SEARCH_GROUPS.filter((g) => r.groups[g].total > 0).map((g) => (
                    <section key={g} className={s.card} aria-labelledby={`sg-${g}`}>
                      <h2 id={`sg-${g}`} className={s.cardTitle}>{t(`search.g.${g}`)} ({r.groups[g].total})</h2>
                      <ul className={s.hits}>
                        {g === 'complaints' && r.groups.complaints.hits.map((h) => (
                          <li key={h.ncrp_ack_no}>{h.revision_id !== null
                            ? <Link to={href('complaint', { id: h.revision_id })} className="mono">{h.ncrp_ack_no}</Link>
                            : <span className="mono">{h.ncrp_ack_no}</span>}{h.synthetic && <span className="small"> · {t('case.synthetic')}</span>}</li>
                        ))}
                        {g === 'websites' && r.groups.websites.hits.map((h) => (
                          <li key={h.id}><Link to={href('website', { id: h.id })} className="mono">{h.value}</Link></li>
                        ))}
                        {g === 'identifiers' && r.groups.identifiers.hits.map((h) => (
                          <li key={h.id}><Link to={href('identifier', { id: h.id })}><span>{t(`indicator.${h.type}`, { defaultValue: h.type })}: </span><span className="mono">{h.value}</span></Link></li>
                        ))}
                        {g === 'notices' && r.groups.notices.hits.map((h) => (
                          <li key={h.id}><Link to={href('notices')} className="mono">{h.ref_no}</Link></li>
                        ))}
                        {g === 'campaigns' && r.groups.campaigns.hits.map((h) => (
                          <li key={h.id}><Link to={`${href('campaigns')}?id=${h.id}`}>{h.code}</Link>
                            {h.website && <span className="small"> · <span className="mono">{h.website}</span></span>}</li>
                        ))}
                      </ul>
                      {r.groups[g].total > r.groups[g].hits.length && (
                        <p className="small">{t('search.more', { shown: r.groups[g].hits.length, total: r.groups[g].total })}{' '}
                          <MoreLink group={g} text={text} />
                        </p>
                      )}
                    </section>
                  ))}
                </div>
              )
            }}
          </QueryView>
        </>
      )}
    </div>
  )
}

/** Where the full list of a group lives, with the same text as its filter. */
function MoreLink({ group, text }: { group: (typeof SEARCH_GROUPS)[number]; text: string }) {
  const { t } = useTranslation()
  const to = group === 'websites' ? `${href('websites')}?find=${encodeURIComponent(text)}`
    : group === 'identifiers' ? `${href('identifiers')}?find=${encodeURIComponent(text)}`
      : group === 'complaints' ? `${href('queue')}?step=all&find=${encodeURIComponent(text)}`
        : group === 'notices' ? href('notices') : href('campaigns')
  return <Link to={to}>{t('search.see_all')}</Link>
}
