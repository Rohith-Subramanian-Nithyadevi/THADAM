// F22: campaigns (websites that share something strong), why each pair is linked, and the officer's corrections.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { changeCampaign, getCampaign, listCampaigns, type CampaignDetail, type CampaignLink, type LinkProof } from '../campaigns'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import { PageHead, WithInfo } from '../ui/Info'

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

function Proof({ p, name }: { p: LinkProof; name: string }) {
  const { t } = useTranslation()
  return (
    <div className="small">
      <b>{name}</b>: {p.value} <span>({t(`campaigns.source.${p.source}`, { defaultValue: p.source })}
      {p.capture_id ? ` ${p.capture_id}` : p.revision_id ? ` ${p.revision_id}` : p.snapshot_id ? ` ${p.snapshot_id}` : ''})</span>
    </div>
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
  const label = (l: CampaignLink) => (i18n.language === 'ta' ? l.label_ta : l.label_en)

  return (
    <Loading state={state}>
      {c && (
        <section aria-labelledby="camp-h">
          <h2 className="part" id="camp-h">{c.code}: {t('campaigns.summary', { websites: c.websites, complaints: c.complaints })}</h2>
          <p className="small">{t(`campaigns.status.${c.status}`)} · {t('campaigns.amount', { amount: c.reported_amount.toLocaleString('en-IN') })}</p>
          <p className="small">{t('campaigns.lead')}</p>
          {(c.leads ?? []).length > 0 && (
            <div className="box" role="region" aria-label={t('campaigns.reemerged_title')}>
              <WithInfo about={t('campaigns.reemerged_title')} info={t('campaigns.reemerged_what')}><h3>{t('campaigns.reemerged_title')}</h3></WithInfo>
              <ul>{c.leads.map((l) => (
                <li key={l.id}>
                  <span className="mono">{l.website}</span>: {t('campaigns.reemerged_gap', { days: l.gap_days, status: t(`campaigns.status.${l.campaign_status}`) })}
                  <ul className="small">{l.reasons.map((r, i) => <li key={i}>{r.label_en}{r.value ? <>: <span className="mono">{r.value}</span></> : null}</li>)}</ul>
                </li>
              ))}</ul>
            </div>
          )}
          <Graph c={c} />
          <div className="box list">
            <table aria-label={t('campaigns.links')}>
              <thead><tr>
                <th scope="col">{t('campaigns.col.pair')}</th><th scope="col">{t('campaigns.col.why')}</th>
                <th scope="col">{t('campaigns.col.proof')}</th></tr></thead>
              <tbody>{links.map((l) => (
                <tr key={`${l.a.id}-${l.b.id}-${l.type}`}>
                  <td>{l.a.name}<br />{l.b.name}</td>
                  <td>{label(l)}<div><span className={`badge ${l.strength === 'strong' ? 'lv-medium' : 'st-unknown'}`}>{t(`campaigns.${l.strength}`)}</span></div></td>
                  <td><Proof p={l.a.proof} name={l.a.name} /><Proof p={l.b.proof} name={l.b.name} /></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {weak > 0 && (
            <p><button type="button" className="linkish" aria-expanded={showWeak} onClick={() => setShowWeak(!showWeak)}>
              {t(showWeak ? 'campaigns.hide_weak' : 'campaigns.show_weak', { n: weak })}</button></p>
          )}
          {officer && (
            <div className="box">
              <label htmlFor="camp-reason">{t('campaigns.reason')}</label>
              <input id="camp-reason" type="text" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
              {error && <p className="err" role="alert">{error}</p>}
              <p>
                <label htmlFor="camp-site">{t('campaigns.take_out')}</label>{' '}
                <select id="camp-site" value={website} onChange={(e) => setWebsite(e.target.value)}>
                  <option value="">{t('campaigns.choose')}</option>
                  {c.members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>{' '}
                <button type="button" className="act" disabled={!website}
                  onClick={() => void act(`${c.id}/split`, { website_id: Number(website) })}>{t('campaigns.do_split')}</button>
              </p>
              {others.length > 0 && (
                <p>
                  <label htmlFor="camp-other">{t('campaigns.join_with')}</label>{' '}
                  <select id="camp-other" value={other} onChange={(e) => setOther(e.target.value)}>
                    <option value="">{t('campaigns.choose')}</option>
                    {others.map((o) => <option key={o.id} value={o.id}>{o.code}</option>)}
                  </select>{' '}
                  <button type="button" className="act" disabled={!other}
                    onClick={() => void act('merge', { campaign_ids: [c.id, Number(other)] })}>{t('campaigns.do_merge')}</button>
                </p>
              )}
              <p>
                <label htmlFor="camp-status">{t('campaigns.set_status')}</label>{' '}
                <select id="camp-status" value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="">{t('campaigns.choose')}</option>
                  {['open', 'actioned', 'closed'].filter((s) => s !== c.status).map((s) => <option key={s} value={s}>{t(`campaigns.status.${s}`)}</option>)}
                </select>{' '}
                <button type="button" className="act" disabled={!status}
                  onClick={() => void act(`${c.id}/status`, { status })}>{t('campaigns.do_status')}</button>
              </p>
            </div>
          )}
          <h3>{t('campaigns.history')}</h3>
          <ul className="small">{c.history.map((h, i) => (
            <li key={i}>{when(h.at)}: {t(`campaigns.event.${h.kind}`)}{h.by ? ` (${h.by})` : ''}{h.detail.reason ? `: ${h.detail.reason}` : ''}</li>
          ))}</ul>
        </section>
      )}
    </Loading>
  )
}

export default function CampaignsPage({ me, onSessionEnded }: { me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => listCampaigns(), []), onSessionEnded)
  // A website profile links here with ?id= (Stage 5), so the campaign opens at once.
  const [open, setOpen] = useState<number | null>(() => Number(new URLSearchParams(window.location.search).get('id')) || null)
  const all = state.data?.campaigns ?? []
  const shown = all.find((c) => c.id === open)

  return (
    <>
      <PageHead title={t('campaigns.title')} info={[t('campaigns.what'), t('campaigns.next')]} />
      <Loading state={state}>
        {all.length === 0 ? <p>{t('campaigns.none')}</p> : (
          <div className="box list">
            <table aria-label={t('campaigns.title')}>
              <thead><tr>
                <th scope="col">{t('campaigns.col.code')}</th><th scope="col">{t('campaigns.col.websites')}</th>
                <th scope="col" className="num">{t('campaigns.col.complaints')}</th><th scope="col" className="num">{t('campaigns.col.amount')}</th>
                <th scope="col">{t('campaigns.col.status')}</th></tr></thead>
              <tbody>{all.map((c) => (
                <tr key={c.id}>
                  <td className="nw"><button type="button" className="linkish" aria-current={c.id === open ? 'true' : undefined} onClick={() => setOpen(c.id)}>{c.code}</button></td>
                  <td><b>{c.websites}</b><div className="small">{c.names.slice(0, 4).join(', ')}{c.websites > 4 ? ' …' : ''}</div>{(c.leads ?? 0) > 0 && <div className="small"><b>{t('campaigns.leads_n', { n: c.leads })}</b></div>}</td>
                  <td className="num">{c.complaints.toLocaleString('en-IN')}</td>
                  <td className="num">{c.reported_amount.toLocaleString('en-IN')}</td>
                  <td>{t(`campaigns.status.${c.status}`)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loading>
      {shown && <Detail key={shown.id} id={shown.id} me={me} others={all.filter((c) => c.id !== shown.id)}
        onChanged={() => void state.reload()} onSessionEnded={onSessionEnded} />}
    </>
  )
}
