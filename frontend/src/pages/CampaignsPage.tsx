// F22: campaigns (websites that share something strong), why each pair is linked, and the officer's corrections.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { changeCampaign, getCampaign, listCampaigns, type CampaignDetail, type CampaignLink, type LinkProof } from '../campaigns'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { PageHead, WithInfo } from '../ui/Info'
import { EmptyState } from '../ui/States'
import { TraceStep, TraceSteps } from '../ui/TraceSteps'
import css from './Campaigns.module.css'

const DRAWN = 8   // more websites than this and the lines and names cover each other

// A small fixed drawing: websites on a circle, strong links solid, weak links dashed. The table below says the same
// thing in words, so the drawing is decoration for screen readers.
function Graph({ c }: { c: CampaignDetail }) {
  const nodes = c.members
  const at = (i: number) => {
    const angle = (2 * Math.PI * i) / nodes.length - Math.PI / 2
    return { x: 300 + 200 * Math.cos(angle), y: 170 + 120 * Math.sin(angle) }
  }
  const index = new Map(nodes.map((n, i) => [n.id, i]))
  const pairs = new Map<string, { a: number; b: number; strong: boolean }>()
  for (const l of c.links) {
    const a = index.get(l.a.id)
    const b = index.get(l.b.id)
    if (a === undefined || b === undefined) continue
    const key = `${a}-${b}`
    pairs.set(key, { a, b, strong: l.strength === 'strong' || (pairs.get(key)?.strong ?? false) })
  }
  return (
    <svg className="graph" viewBox="0 0 600 340" aria-hidden="true">
      {[...pairs.values()].map((p) => (
        <line key={`${p.a}-${p.b}`} x1={at(p.a).x} y1={at(p.a).y} x2={at(p.b).x} y2={at(p.b).y}
          className={p.strong ? 'edge-strong' : 'edge-weak'} />
      ))}
      {nodes.map((n, i) => (
        <g key={n.id}>
          <circle cx={at(i).x} cy={at(i).y} r="7" />
          <text x={at(i).x} y={at(i).y + (at(i).y < 170 ? -12 : 22)} textAnchor="middle">{n.name}</text>
        </g>
      ))}
    </svg>
  )
}

/** One thing that websites share, with every website that has it: 20 rows instead of one row for each of 204 pairs. */
interface Shared { key: string; type: string; strength: CampaignLink['strength']; en: string; ta: string; value: string | null; sites: Map<number, { name: string; proof: LinkProof }> }
function shared(links: CampaignLink[]): Shared[] {
  const by = new Map<string, Shared>()
  for (const l of links) {
    const same = l.a.proof.value === l.b.proof.value
    const key = same ? `${l.type}|${l.a.proof.value}` : `${l.type}|${l.a.id}|${l.b.id}`
    const row = by.get(key) ?? { key, type: l.type, strength: l.strength, en: l.label_en, ta: l.label_ta, value: same ? l.a.proof.value : null, sites: new Map() }
    for (const e of [l.a, l.b]) if (!row.sites.has(e.id)) row.sites.set(e.id, { name: e.name, proof: e.proof })
    by.set(key, row)
  }
  return [...by.values()].sort((x, y) => (x.strength === y.strength ? y.sites.size - x.sites.size : x.strength === 'strong' ? -1 : 1))
}

/** Events that say the same thing at the same minute are one line with their number. */
function repeated(history: CampaignDetail['history']): [CampaignDetail['history'][number], number][] {
  const out: [CampaignDetail['history'][number], number][] = []
  for (const h of history) {
    const last = out.at(-1)
    const same = (x: typeof h) => [x.kind, x.by, x.detail.reason, when(x.at)].join('|')
    if (last && same(last[0]) === same(h)) last[1] += 1
    else out.push([h, 1])
  }
  return out
}

function Proof({ p, name, value }: { p: LinkProof; name: string; value: boolean }) {
  const { t } = useTranslation()
  return (
    <li className="small">
      <b>{name}</b>{value ? `: ${p.value}` : ''} ({t(`campaigns.source.${p.source}`, { defaultValue: p.source })}
      {p.capture_id ? ` ${p.capture_id}` : p.revision_id ? ` ${p.revision_id}` : p.snapshot_id ? ` ${p.snapshot_id}` : ''})
    </li>
  )
}

function Detail({ id, me, others, onChanged, onSessionEnded }: {
  id: number; me: Me; others: { id: number; code: string }[]; onChanged: () => void; onSessionEnded: () => void
}) {
  const { t, i18n } = useTranslation()
  const state = useLoad(useCallback(() => getCampaign(id), [id]), onSessionEnded)
  const refusal = useRefusal()
  const [reason, setReason] = useState('')
  const [website, setWebsite] = useState('')
  const [other, setOther] = useState('')
  const [status, setStatus] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [showWeak, setShowWeak] = useState(false)
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  const c = state.data

  const act = async (path: string, body: Record<string, unknown>) => {
    setError(null)
    if (reason.trim().length < 3) return setError(t('campaigns.reason_needed'))
    const r = await changeCampaign(path, { ...body, reason: reason.trim() })
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setReason('')
    setWebsite('')
    setOther('')
    setStatus('')
    onChanged()
    void state.reload()
  }
  const weak = c?.links.filter((l) => l.strength === 'weak').length ?? 0
  const links = c?.links.filter((l) => showWeak || l.strength === 'strong') ?? []

  return (
    <Loading state={state}>
      {c && (
        <section className={css.detail} aria-label={c.code}>
          <PageHead title={c.code} info={[t('campaigns.what'), t('campaigns.legend')]}
            tag={t(`campaigns.status.${c.status}`)} />
          <dl className={`box ${css.strip}`}>
            <div><dt>{t('campaigns.col.websites')}</dt><dd>{c.websites.toLocaleString('en-IN')}</dd></div>
            <div><dt>{t('campaigns.col.complaints')}</dt><dd>{c.complaints.toLocaleString('en-IN')}</dd></div>
            <div><dt>{t('campaigns.col.amount')}</dt><dd>₹{c.reported_amount.toLocaleString('en-IN')}</dd></div>
          </dl>
          <p>{t('campaigns.lead')}</p>
          {(c.leads ?? []).length > 0 && (
            <div className="box inset" role="region" aria-label={t('campaigns.reemerged_title')}>
              <WithInfo about={t('campaigns.reemerged_title')} info={t('campaigns.reemerged_what')}><h2>{t('campaigns.reemerged_title')}</h2></WithInfo>
              <ul>{c.leads.map((l) => (
                <li key={l.id}>
                  <span className="mono">{l.website}</span>: {t('campaigns.reemerged_gap', { days: l.gap_days, status: t(`campaigns.status.${l.campaign_status}`) })}
                  <ul className="small">{l.reasons.map((r, i) => <li key={i}>{r.label_en}{r.value ? <>: <span className="mono">{r.value}</span></> : null}</li>)}</ul>
                </li>
              ))}</ul>
            </div>
          )}
          {c.members.length <= DRAWN && <Graph c={c} />}
          <div className="box list">
            <table aria-label={t('campaigns.links')} className={css.shared}>
              <thead><tr>
                <th scope="col">{t('campaigns.col.why')}</th><th scope="col">{t('campaigns.col.pair')}</th>
                <th scope="col">{t('campaigns.col.proof')}</th></tr></thead>
              <tbody>{shared(links).map((r) => (
                <tr key={r.key}>
                  <td>{i18n.language === 'ta' ? r.ta : r.en}{r.value && <div><b>{r.value}</b></div>}
                    {r.strength === 'weak' && <div><span className="badge st-unknown">{t('campaigns.weak')}</span></div>}</td>
                  <td>{[...r.sites.values()].map((x) => x.name).join(', ')}</td>
                  <td><details><summary>{t('campaigns.seen', { n: r.sites.size })}</summary>
                    <ul>{[...r.sites].map(([id, x]) => <Proof key={id} p={x.proof} name={x.name} value={r.value === null} />)}</ul></details></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {weak > 0 && (
            <p><button type="button" className="linkish" aria-expanded={showWeak} onClick={() => setShowWeak(!showWeak)}>
              {t(showWeak ? 'campaigns.hide_weak' : 'campaigns.show_weak', { n: weak })}</button></p>
          )}
          {officer && (
            <details className="fold">
              <summary>{t('campaigns.correct')}</summary>
              <div className={css.rows}>
                <div className={css.wide}>
                  <label htmlFor="camp-reason">{t('campaigns.reason')}</label>
                  <input id="camp-reason" className="field" type="text" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
                  {error && <p className="err" role="alert">{error}</p>}
                </div>
                <div className={css.row}>
                  <label htmlFor="camp-site">{t('campaigns.take_out')}</label>
                  <select id="camp-site" className="field" value={website} onChange={(e) => setWebsite(e.target.value)}>
                    <option value="">{t('campaigns.choose')}</option>
                    {c.members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select>
                  <button type="button" className="plain" disabled={!website}
                    onClick={() => void act(`${c.id}/split`, { website_id: Number(website) })}>{t('campaigns.do_split')}</button>
                </div>
                {others.length > 0 && (
                  <div className={css.row}>
                    <label htmlFor="camp-other">{t('campaigns.join_with')}</label>
                    <select id="camp-other" className="field" value={other} onChange={(e) => setOther(e.target.value)}>
                      <option value="">{t('campaigns.choose')}</option>
                      {others.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                    </select>
                    <button type="button" className="plain" disabled={!other}
                      onClick={() => void act('merge', { campaign_ids: [c.id, Number(other)] })}>{t('campaigns.do_merge')}</button>
                  </div>
                )}
                <div className={css.row}>
                  <label htmlFor="camp-status">{t('campaigns.set_status')}</label>
                  <select id="camp-status" className="field" value={status} onChange={(e) => setStatus(e.target.value)}>
                    <option value="">{t('campaigns.choose')}</option>
                    {['open', 'actioned', 'closed'].filter((x) => x !== c.status).map((x) => <option key={x} value={x}>{t(`campaigns.status.${x}`)}</option>)}
                  </select>
                  <button type="button" className="plain" disabled={!status}
                    onClick={() => void act(`${c.id}/status`, { status })}>{t('campaigns.do_status')}</button>
                </div>
              </div>
            </details>
          )}
          {c.history.length > 0 && (
            <details className="fold">
              <summary>{t('campaigns.history')}</summary>
              <div className="foldbody"><TraceSteps as="ul">{repeated(c.history).map(([h, times], i) => (
                <TraceStep key={i}>{t(`campaigns.event.${h.kind}`)}{times > 1 ? ` (${times})` : ''}{h.detail.reason ? `: ${h.detail.reason}` : ''}
                  <span>{when(h.at)}{h.by ? `, ${h.by}` : ''}</span></TraceStep>
              ))}</TraceSteps></div>
            </details>
          )}
        </section>
      )}
    </Loading>
  )
}

export default function CampaignsPage({ me, onSessionEnded }: { me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => listCampaigns(), []), onSessionEnded)
  // The open group is in the address (?id=), so Back returns to the list and a website can link to it.
  const { search } = useLocation()
  const open = Number(search.get('id')) || null
  const all = state.data?.campaigns ?? []
  const shown = all.find((c) => c.id === open)

  if (shown) {
    return (
      <>
        <p className="back"><Link to={href('campaigns')}>{t('nav.campaigns')}</Link></p>
        <Detail key={shown.id} id={shown.id} me={me} others={all.filter((c) => c.id !== shown.id)}
          onChanged={() => void state.reload()} onSessionEnded={onSessionEnded} />
      </>
    )
  }
  return (
    <>
      <PageHead title={t('campaigns.title')} info={[t('campaigns.what'), t('campaigns.next')]} />
      <Loading state={state}>
        {all.length === 0 ? <EmptyState title={t('campaigns.none')} /> : (
          <div className="box list">
            <table aria-label={t('campaigns.title')}>
              <thead><tr>
                <th scope="col">{t('campaigns.col.code')}</th><th scope="col">{t('campaigns.col.websites')}</th>
                <th scope="col" className="num">{t('campaigns.col.complaints')}</th><th scope="col" className="num">{t('campaigns.col.amount')}</th>
                <th scope="col">{t('campaigns.col.status')}</th></tr></thead>
              <tbody>{all.map((c) => (
                <tr key={c.id}>
                  <td className="nw"><button type="button" className="linkish" onClick={() => setSearch({ id: String(c.id) }, { push: true })}>{c.code}</button></td>
                  <td><b>{c.websites}</b><div className="small">{c.names.slice(0, 4).join(', ')}{c.websites > 4 ? ' …' : ''}</div>{(c.leads ?? 0) > 0 && <div className="small"><b>{t('campaigns.leads_n', { n: c.leads })}</b></div>}</td>
                  <td className="num">{c.complaints.toLocaleString('en-IN')}</td>
                  <td className="num nw">₹{c.reported_amount.toLocaleString('en-IN')}</td>
                  <td>{t(`campaigns.status.${c.status}`)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loading>
    </>
  )
}
