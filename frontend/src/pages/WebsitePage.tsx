// Stage 5 (DECISIONS C57, Stage 2 design W6/W8): the whole story of one website on one page.
// - A website is a registrable domain with all its addresses. Scores, visits and payment analysis are per address
//   (as stored); the address picker chooses which one those tabs show. Domain facts and blacklist are per domain.
// - The tabs reuse the case view's working parts unchanged (visit, domain, payment, reasons, blacklist).
// - "Story at a glance" is not written by AI: it is the red flags that were found, heaviest first, each in its rule's
//   own words, plus status and link facts. Each line opens the tab it comes from.
// - No decision controls here: officers decide per record on its case page, so maker != checker stays simple.
import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import {
  getCapture, getCaptures, getFraudTypes, getScore, getWebsiteTypes, type Flag,
} from '../cases'
import { StatusBadge, useLabel, when } from '../components/CaseBits'
import { Badge } from '../ui/Badge'
import { DataTable, type Column } from '../ui/DataTable'
import { Hash } from '../ui/Hash'
import { LinkGraph } from '../ui/LinkGraph'
import { AiBlock } from '../ui/Provenance'
import { Fact, RiskFacts } from '../ui/RiskFacts'
import { EmptyState, ErrorState, LoadingState, QueryView } from '../ui/States'
import { getLinks, getSite, type HistoryLine, type Link as SiteLink, type Site, type SiteRecord } from '../websites'
import BlacklistBox from './BlacklistBox'
import { Domain, Reasons, Visit } from './CasePage'
import InvestigatorBox from './InvestigatorBox'
import PaymentTab from './PaymentTab'
import WatchBox from './WatchBox'
import { reviewWords } from './WebsitesPage'
import s from './Website.module.css'
import { Info, WithInfo } from '../ui/Info'

const TABS = ['summary', 'visits', 'domain', 'blacklist', 'payment', 'risk', 'links', 'complaints', 'history'] as const
type Tab = (typeof TABS)[number]
// Four parts; the checks sit side by side inside the second one. Each keeps its own address, so old links still open it.
const CHECKS: readonly Tab[] = ['risk', 'visits', 'domain', 'blacklist', 'payment', 'links']
const PARTS: readonly Tab[] = ['summary', 'risk', 'complaints', 'history']
const STORY_MAX = 6

export default function WebsitePage({ id, me, onSessionEnded }: { id: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const tab: Tab = (TABS as readonly string[]).includes(search.get('tab') ?? '') ? search.get('tab') as Tab : 'summary'
  const site = useQuery({ queryKey: ['site', id], queryFn: () => unwrap(getSite(id)) })
  const asked = Number(search.get('a')) || id
  const addr = site.data?.addresses.find((a) => a.id === asked) ?? site.data?.addresses.find((a) => a.id === id) ?? null
  const sel = addr?.id ?? id
  const domainId = site.data?.addresses.find((a) => a.type === 'domain')?.id ?? sel

  return (
    <div className={s.page}>
      <p className="back"><Link to={href('websites')}>{t('nav.websites')}</Link></p>
      {site.isError && <ErrorState error={site.error} onRetry={() => void site.refetch()} />}
      {site.isPending && <LoadingState lines={4} />}
      {site.data && (
        <>
          <Header site={site.data} sel={sel} />
          <div className="tabs" role="group" aria-label={t('site.parts')}>
            {PARTS.map((k) => (
              <button key={k} type="button" aria-pressed={tab === k || (k === 'risk' && CHECKS.includes(tab))}
                onClick={() => setSearch({ tab: k === 'summary' ? null : k }, { push: true })}>
                {t(`site.part.${k}`)}{k === 'complaints' ? ` (${new Set(site.data.records.map((r) => r.ncrp_ack_no)).size})` : ''}
              </button>
            ))}
          </div>
          {CHECKS.includes(tab) && (
            <div className="tabs sub" role="group" aria-label={t('site.checks')}>
              {CHECKS.map((k) => (
                <button key={k} type="button" aria-pressed={tab === k} onClick={() => setSearch({ tab: k }, { push: true })}>{t(`site.tab.${k}`)}</button>
              ))}
            </div>
          )}
          {tab === 'summary' && <Summary site={site.data} sel={sel} domainId={domainId} me={me} onSessionEnded={onSessionEnded} />}
          {tab === 'visits' && <Visit key={sel} site={sel} me={me} onSessionEnded={onSessionEnded} />}
          {tab === 'domain' && (
            <>
              <Domain key={domainId} site={domainId} me={me} onSessionEnded={onSessionEnded} bare />
              <InvestigatorBox site={domainId} me={me} onSessionEnded={onSessionEnded} level={2} />
            </>
          )}
          {tab === 'blacklist' && <BlacklistBox key={domainId} site={domainId} onSessionEnded={onSessionEnded} />}
          {tab === 'payment' && <PaymentTab key={sel} site={sel} me={me} onChanged={() => undefined} onSessionEnded={onSessionEnded} />}
          {tab === 'risk' && <RiskTab sel={sel} me={me} onSessionEnded={onSessionEnded} />}
          {tab === 'links' && <LinksTab id={id} name={site.data.website.name} />}
          {tab === 'complaints' && <Complaints records={site.data.records} />}
          {tab === 'history' && <History site={site.data} />}
        </>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- header

function Header({ site, sel }: { site: Site; sel: number }) {
  const { t } = useTranslation()
  const w = site.website
  const addr = site.addresses.find((a) => a.id === sel)!
  const sc = addr.score
  const covered = !addr.visit.outcome && addr.type === 'domain' && site.addresses.some((a) => a.type === 'url' && a.visit.outcome)
  return (
    <header className={s.head}>
      <h1 className="mono">{w.name}</h1>
      <p className={s.facts}>
        <StatusBadge status={w.status} />
        {w.watching ? <Badge tone="neutral">{t('site.watching', { tier: t(`site.tier.${w.watching.tier}`, { defaultValue: w.watching.tier }) })}</Badge>
          : <span className="small">{t('site.not_watching')}</span>}
        {w.campaign && <Link to={`${href('campaigns')}?id=${w.campaign.id}`}>{t('site.in_campaign', { code: w.campaign.code })}</Link>}
      </p>
      {site.addresses.length > 1 && (
        <div className={s.picker}>
          <label htmlFor="site-addr">{t('site.address')}</label>
          <select id="site-addr" className="field mono" value={sel} onChange={(e) => setSearch({ a: e.target.value })}>
            {site.addresses.map((a) => (
              <option key={a.id} value={a.id}>{a.value}{a.records ? `, ${t('site.addr_records', { count: a.records })}` : ''}</option>
            ))}
          </select>
          <Info about={t('site.address')}><p>{t('site.address_help')}</p><p>{t('site.score_note')}</p></Info>
        </div>
      )}
      <div className={`box ${s.nums}`}>
        <RiskFacts score={sc}>
          {sc && sc.payment_risk_pct !== null && <Fact label={t('site.col.payment')}>{sc.payment_risk_pct}%</Fact>}
          <Fact label={t('site.col.visit')} note={addr.visit.outcome ? when(addr.visit.at) : covered ? t('site.visit_covered') : undefined}>
            {addr.visit.outcome ? t(`outcome.${addr.visit.outcome}`, { defaultValue: addr.visit.outcome })
              : t(covered ? 'site.visit_other' : 'site.visit_none')}
          </Fact>
        </RiskFacts>
      </div>
    </header>
  )
}

// ---------------------------------------------------------------- summary

function Summary({ site, sel, domainId, me, onSessionEnded }: { site: Site; sel: number; domainId: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const score = useQuery({ queryKey: ['score', sel], queryFn: () => unwrap(getScore(sel)) })
  const links = useQuery({ queryKey: ['links', sel], queryFn: () => unwrap(getLinks(sel)) })
  const types = useQuery({ queryKey: ['website-types'], queryFn: () => unwrap(getWebsiteTypes()), staleTime: Infinity })
  const frauds = useQuery({ queryKey: ['fraud-types'], queryFn: () => unwrap(getFraudTypes()), staleTime: Infinity })
  const go = (tab: Tab) => setSearch({ tab }, { push: true })
  const found: Flag[] = (score.data?.score?.flags ?? []).filter((f) => f.applicable && f.result === true)
    .sort((a, b) => b.weight - a.weight)
  const strong = (links.data?.links ?? []).filter((l) => l.strength === 'strong')
  const typeName = (code: string) => {
    const w = types.data?.website_types.find((x) => x.code === code)
    return w ? label.type(w) : code
  }
  const fraudName = (code: string) => {
    const f = frauds.data?.fraud_types.find((x) => x.code === code)
    return f ? label.pick(f.label, f.label_ta) : code
  }
  const steps = byComplaint(site.records).reduce((a, r) => ({ ...a, [r.step]: a[r.step] + 1 }), { to_decide: 0, to_approve: 0, done: 0 })
  const all = byComplaint(site.records)
  const open = all.filter((r) => r.step !== 'done')
  const linked = [...new Set(strong.map((l) => l.other.name))]
  const linkedNames = linked.slice(0, 3).join(', ') + (linked.length > 3 ? ` ${t('site.story.and_more', { count: linked.length - 3 })}` : '')
  return (
    <div className={s.grid}>
      <div className={s.stack}>
        <section className="box panel" aria-labelledby="story-title">
          <WithInfo about={t('site.story.title')} info={t('site.story.note')}><h2 id="story-title">{t('site.story.title')}</h2></WithInfo>
          <div className="body">
            {score.isPending && <LoadingState lines={3} />}
            {score.isError && <ErrorState error={score.error} onRetry={() => void score.refetch()} />}
            {score.data && (
              <ul className={s.story}>
                {score.data.score === null && <li>{t('site.story.not_scored')}</li>}
                {found.slice(0, STORY_MAX).map((f) => (
                  <li key={f.id}>
                    <button type="button" className="linkish" onClick={() => go('risk')}>{label.pick(f.reason_en, f.reason_ta)}</button>
                    <div className="small">{label.pick(f.title_en, f.title_ta)}</div>
                  </li>
                ))}
                {found.length > STORY_MAX && <li className="small">{t('site.story.more', { count: found.length - STORY_MAX })}</li>}
                {score.data.score !== null && found.length === 0 && <li>{t('site.story.no_flags')}</li>}
                <li>
                  <button type="button" className="linkish" onClick={() => go('blacklist')}>{t('site.story.status', { status: t(`status_label.${site.website.status}`, { defaultValue: site.website.status }) })}</button>
                </li>
                {linked.length > 0 && (
                  <li><button type="button" className="linkish" onClick={() => go('links')}>
                    {t('site.story.links', { count: linked.length, names: linkedNames })}
                  </button></li>
                )}
              </ul>
            )}
          </div>
        </section>
        <Shot sel={sel} />
      </div>
      <div className={s.stack}>
        {site.ai ? (
          <AiBlock title={t('site.ai.title')}
            meta={t('site.ai.meta', { model: site.ai.model ?? '–', when: when(site.ai.at), version: site.ai.prompt_version ?? '–' })}>
            <ol className={s.aiList}>
              {site.ai.website_types.map((w) => (
                <li key={w.code}>{typeName(w.code)} <span className="small">({t('site.ai.estimate', { pct: Math.round(Number(w.confidence) * 100) })})</span></li>
              ))}
            </ol>
            {site.ai.fraud_types.length > 0 && (
              <p className="small">{t('site.ai.fraud')} {site.ai.fraud_types.map((f) => fraudName(f.code)).join(', ')}</p>
            )}
            <p className="small">{t('site.ai.note')}</p>
          </AiBlock>
        ) : <p className="box body pad small">{t('site.ai.none')}</p>}
        <section className="box panel" aria-labelledby="dec-title">
          <WithInfo about={t('site.dec.title')} info={t('site.dec.note')}><h2 id="dec-title">{t('site.dec.title')}</h2></WithInfo>
          <div className="body">
            <p>{t('site.dec.cases', { count: all.length })} {reviewWords(steps, t)}</p>
            {open.length > 0 && (
              <ul className={`vals ${s.cases}`}>{open.slice(0, 3).map((r) => (
                <li key={r.revision_id}><Link to={href('complaint', { id: r.revision_id })}>{r.ncrp_ack_no}</Link>{' '}
                  <Badge tone="neutral" family="review">{t(`site.review.${r.step}`)}</Badge></li>))}</ul>
            )}
            {open.length > 3 && (
              <p className="small"><button type="button" className="linkish" onClick={() => go('complaints')}>{t('site.dec.more', { count: open.length - 3 })}</button></p>
            )}
          </div>
        </section>
        <WatchBox site={domainId} me={me} onSessionEnded={onSessionEnded} />
      </div>
    </div>
  )
}

function Shot({ sel }: { sel: number }) {
  const { t } = useTranslation()
  const list = useQuery({ queryKey: ['captures', sel], queryFn: () => unwrap(getCaptures(sel)) })
  const best = list.data?.captures.find((c) => c.outcome === 'success' && c.capture_id !== null)?.capture_id ?? null
  const cap = useQuery({ queryKey: ['capture', best], queryFn: () => unwrap(getCapture(best!)), enabled: best !== null })
  if (list.isPending || (best !== null && cap.isPending)) return <LoadingState lines={2} />
  if (best === null || !cap.data?.screenshot_sha256) return <p className="box body pad small">{t('site.shot.none')}</p>
  const c = cap.data
  // A full-page picture this small holds one flat colour. With no title either, an empty frame would look like a fault,
  // so it is said in words; the picture itself stays one press away.
  const size = c.files.find((f) => f.sha256 === c.screenshot_sha256)?.size ?? Infinity
  const blank = !c.page_title && size < 6000
  return (
    <figure className={`box ${s.shot}`}>
      {blank ? <p>{t('site.shot.blank')}</p>
        : <img src={`/api/v1/blobs/${c.screenshot_sha256}`} alt={t('case.visit.shot_alt', { url: c.final_url ?? c.input_url })} loading="lazy" />}
      <figcaption className="small">
        {t('site.shot.caption', { when: when(c.finished_at) })} <Hash value={c.screenshot_sha256!} />
        <a href={`/api/v1/blobs/${c.screenshot_sha256}`} target="_blank" rel="noreferrer">{t('site.shot.full')}</a>
      </figcaption>
    </figure>
  )
}

// ---------------------------------------------------------------- risk

function RiskTab({ sel, me, onSessionEnded }: { sel: number; me: Me; onSessionEnded: () => void }) {
  const qc = useQueryClient()
  const score = useQuery({ queryKey: ['score', sel], queryFn: () => unwrap(getScore(sel)) })
  return (
    <QueryView query={score} lines={6}>
      {(d) => <Reasons site={sel} score={d.score} me={me} onSessionEnded={onSessionEnded}
        onChanged={() => void qc.invalidateQueries({ queryKey: ['score', sel] })} />}
    </QueryView>
  )
}

// ---------------------------------------------------------------- links (W8)

function LinksTab({ id, name }: { id: number; name: string }) {
  const { t } = useTranslation()
  const label = useLabel()
  const { search } = useLocation()
  const weak = search.get('weak') === '1'
  const picture = search.get('view') === 'picture'
  const q = useQuery({ queryKey: ['links', id], queryFn: () => unwrap(getLinks(id)) })
  const proof = (l: SiteLink) => {
    const p = l.proof_here
    if (!p) return '–'
    const v = typeof p.value === 'string' ? p.value : null
    const src = typeof p.source === 'string' ? p.source.replace(/_/g, ' ') : null
    return [v, src && `(${src})`].filter(Boolean).join(' ')
  }
  const columns: Column<SiteLink>[] = [
    { key: 'strength', header: t('site.links.strength'), cell: (l) => <Badge tone={l.strength === 'strong' ? 'neutral' : 'unknown'}>{t(`site.links.${l.strength}`)}</Badge> },
    { key: 'type', header: t('site.links.type'), cell: (l) => label.pick(l.label_en, l.label_ta) },
    { key: 'other', header: t('site.links.other'), cell: (l) => <Link to={href('website', { id: l.other.id })} className="mono">{l.other.name}</Link> },
    { key: 'proof', header: t('site.links.proof'), secondary: true, cell: (l) => <span className="small mono wrap">{proof(l)}</span> },
    { key: 'since', header: t('site.links.since'), secondary: true, cell: (l) => when(l.first_seen_at) },
  ]
  return (
    <section aria-labelledby="links-title">
      <h2 id="links-title" className="sr-only">{t('site.tab.links')}</h2>
      <div className={s.linkBar}>
        <label className={s.check}><input type="checkbox" checked={weak} onChange={(e) => setSearch({ weak: e.target.checked ? '1' : null })} /> {t('site.links.show_weak')}</label>
        <div className="tabs sub" role="group" aria-label={t('site.links.views')}>
          <button type="button" aria-pressed={!picture} onClick={() => setSearch({ view: null })}>{t('site.links.table')}</button>
          <button type="button" aria-pressed={picture} onClick={() => setSearch({ view: 'picture' })}>{t('site.links.picture')}</button>
        </div>
      </div>
      <QueryView query={q} lines={4}>
        {(d) => {
          const rows = d.links.filter((l) => weak || l.strength === 'strong')
          const hidden = d.links.length - rows.length
          return (
            <>
              {picture
                ? <LinkGraph centre={name} links={rows.map((l) => ({ other: l.other.name, label: label.pick(l.label_en, l.label_ta), strong: l.strength === 'strong' }))} />
                : <DataTable caption={t('site.links.caption', { name })} columns={columns} rows={rows}
                  rowKey={(l) => `${l.type}-${l.other.id}`} empty={<p className="box body pad">{t(d.links.length ? 'site.links.only_weak' : 'site.links.none')}</p>} />}
              {hidden > 0 && <p className="small">{t('site.links.hidden', { count: hidden })}</p>}
              <p className="small">{t('site.links.note')}</p>
            </>
          )
        }}
      </QueryView>
    </section>
  )
}

// ---------------------------------------------------------------- complaints and history

interface Named { revision_id: number; ncrp_ack_no: string; step: SiteRecord['step']; state: string; addresses: string[] }
/** One line per complaint: a complaint that names the address and the domain is still one complaint. */
function byComplaint(records: SiteRecord[]): Named[] {
  const by = new Map<string, Named>()
  for (const r of records) {
    const have = by.get(r.ncrp_ack_no)
    if (!have) { by.set(r.ncrp_ack_no, { ...r, addresses: [r.address.value] }); continue }
    if (!have.addresses.includes(r.address.value)) have.addresses.push(r.address.value)
    // It is finished only when every record of it is.
    if (ORDER.indexOf(r.step) < ORDER.indexOf(have.step)) { have.step = r.step; have.state = r.state }
  }
  return [...by.values()]
}
const ORDER = ['to_decide', 'to_approve', 'done']

function Complaints({ records }: { records: SiteRecord[] }) {
  const { t } = useTranslation()
  const columns: Column<Named>[] = [
    { key: 'ack', header: t('site.c.ack'), width: '30%', cell: (r) => <Link to={href('complaint', { id: r.revision_id })}>{r.ncrp_ack_no}</Link> },
    { key: 'addr', header: t('site.c.address'), width: '40%', secondary: true, cell: (r) => r.addresses.map((a) => <div key={a} className="wrap">{a}</div>) },
    { key: 'step', header: t('site.c.step'), width: '30%', cell: (r) => (
      <><Badge tone={r.step === 'done' ? 'ok' : 'neutral'} family="review">{t(`site.review.${r.step}`)}</Badge>
        {r.state !== 'under_review' && <div className="small">{t(`case.state.${r.state}`, { defaultValue: r.state })}</div>}</>) },
  ]
  return <DataTable quiet caption={t('site.c.caption')} columns={columns} rows={byComplaint(records)} rowKey={(r) => r.ncrp_ack_no}
    empty={<p className="box body pad">{t('site.c.none')}</p>} />
}

function History({ site }: { site: Site }) {
  const { t } = useTranslation()
  const values = useMemo(() => new Map(site.addresses.map((a) => [a.id, a.value])), [site.addresses])
  const acks = useMemo(() => new Map(site.records.map((r) => [r.id, r.ncrp_ack_no])), [site.records])
  const what = (h: HistoryLine) => {
    switch (h.kind) {
      case 'visit': return t(`outcome.${h.value}`, { defaultValue: h.value ?? '' })
      case 'score': return h.value === 'not_scored' ? t('risk.not_scored') : t(`risk.level.${h.value}`, { defaultValue: h.value ?? '' })
      case 'blacklist': return t(`blacklist.state.${h.value}`, { defaultValue: h.value ?? '' })
      case 'decision': return t(`case.action.${h.value}`, { defaultValue: h.value ?? '' })
      case 'approval': return t(`case.h.${h.value}`, { defaultValue: h.value ?? '' })
      default: return h.value ? t(`site.h.value.${h.value}`, { defaultValue: h.value.replace(/_/g, ' ') }) : ''
    }
  }
  if (site.history.length === 0) return <EmptyState title={t('site.h.none')} />
  return (
    <section className="box panel" aria-labelledby="hist-title">
      <h2 id="hist-title">{t('site.tab.history')}</h2>
      <div className={`xscroll ${s.hist}`}>
        <table aria-labelledby="hist-title">
          <thead>
            <tr>{(['when', 'event', 'result', 'about', 'by'] as const).map((k) => <th key={k} scope="col">{t(`site.h.col.${k}`)}</th>)}</tr>
          </thead>
          <tbody>
            {site.history.map((h, i) => (
              <tr key={i}>
                <td className={s.when}>{when(h.at)}</td>
                <td><b>{t(`site.h.kind.${h.kind}`)}</b></td>
                <td>
                  {what(h) || '–'}
                  {/* A score has no officer: the server sends its percentage in the same field. */}
                  {h.kind === 'score' && h.by && ` (${h.by}%)`}
                  {h.remark && <div className="wrap small">“{h.remark}”</div>}
                </td>
                <td className="wrap">
                  {h.address_id !== null && <div>{values.get(h.address_id) ?? `#${h.address_id}`}</div>}
                  {h.record_id !== null && <Link to={href('case', { id: h.record_id })}>{acks.get(h.record_id) ?? `#${h.record_id}`}</Link>}
                </td>
                <td>{h.kind !== 'score' && h.by ? h.by : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {site.history.length >= 300 && <p className="small">{t('site.h.cut')}</p>}
    </section>
  )
}

