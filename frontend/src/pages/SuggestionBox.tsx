// F20: the AI suggestion (PS (k), (l)). Advice only. The percent is the model's own estimate, and that is said here.
// The reasons are quotes from outside: shown as plain text.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { askSuggestion, getSuggestion, type AiPick } from '../cases'
import { useLabel, when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'

const pct = (p: AiPick) => `${Math.round(Number(p.confidence) * 100)}%`

export default function SuggestionBox({ record, me, onSessionEnded }: { record: number; me: Me; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const [msg, setMsg] = useState<string | null>(null)
  const state = useLoad(useCallback(() => getSuggestion(record), [record]), onSessionEnded)
  const s = state.data?.suggestion ?? null
  const ask = async () => {
    const r = await askSuggestion(record)
    if (r.kind === 'signed_out') return onSessionEnded()
    setMsg(r.kind === 'ok' ? null : refusal(r))
    void state.reload()
  }
  // After an abstention the first entry is "undetermined", which the sentence above already says.
  const others = s?.website_types.slice(1) ?? []
  type Signal = NonNullable<typeof s>['signals'][number]
  const name = (x: Signal) => t(`ai.signal.${x.code}`, { defaultValue: x.name })
  const given = s?.signals.filter((x) => x.state === 'given') ?? []
  // What could not be looked at, one line for each reason: the same reason is not repeated for every kind of material.
  const missing = [...(s?.signals ?? []).filter((x) => x.state !== 'given')
    .reduce((m, x) => m.set(x.why ?? '', [...(m.get(x.why ?? '') ?? []), x]), new Map<string, Signal[]>())]
  return (
    <section className="ai" aria-label={t('ai.title')}>
      <h3>{t('ai.title')}</h3>
      <Loading state={state}>
        {!s && <p className="small">{t(state.data?.requested ? 'ai.waiting' : 'ai.none')}</p>}
        {s && (
          <>
            <p className="state"><b>{label.pick(s.website_types[0].label, s.website_types[0].label_ta)}</b>
              {!s.abstained && <> · {t('ai.estimate', { pct: pct(s.website_types[0]) })}</>}</p>
            {s.abstained && <p className="warn2">{t(`ai.why.${s.why_abstained}`, { defaultValue: s.why_abstained ?? '' })}</p>}
            {others.length > 0 && (
              <p className="small">{t(s.abstained ? 'ai.leaned' : 'ai.others')}{' '}
                {others.map((p) => `${label.pick(p.label, p.label_ta)} (${pct(p)})`).join(', ')}</p>
            )}
            <p className="small">{t('ai.fraud')} {label.pick(s.fraud_types[0].label, s.fraud_types[0].label_ta)}</p>
            {s.orders_removed > 0 && <p className="warn2">{t('ai.orders', { n: s.orders_removed })}</p>}
            <details className="fold">
              <summary>{t('ai.reasons')}</summary>
              <div className="foldbody">
                {s.reasons.length === 0 ? <p>{t('ai.no_reasons')}</p> : (
                  <ul>{s.reasons.map((r, i) => (
                    <li key={i}><span>{t(`ai.from.${r.source}`)}</span><div className="wrap">{r.words}</div></li>))}</ul>
                )}
                {s.reasons_dropped > 0 && <p className="small">{t('ai.dropped', { n: s.reasons_dropped })}</p>}
              </div>
            </details>
            <details className="fold">
              <summary>{t('ai.signals', { n: given.length, all: s.signals.length })}</summary>
              <div className="foldbody looked">
                {given.length > 0 && (
                  <div>
                    <h4>{t('ai.looked')}</h4>
                    <ul>{given.map((x) => (
                      <li key={x.code}>{name(x)}
                        {x.used && <span>{t('ai.named')}</span>}
                        {x.facts.map((f, i) => <span key={i}>{f}</span>)}</li>))}</ul>
                  </div>
                )}
                {missing.length > 0 && (
                  <div>
                    <h4>{t('ai.not_available')}</h4>
                    <ul>{missing.map(([why, list]) => <li key={why}>{list.map(name).join(', ')}<span>{why}</span></li>)}</ul>
                  </div>
                )}
              </div>
            </details>
            <p className="small">{t('ai.note', { model: s.model, when: when(s.created_at) })}{!s.page_read && <> {t('ai.no_page')}</>}</p>
            {state.data?.requested && <p className="small" role="status">{t('ai.waiting')}</p>}
          </>
        )}
        {me.role !== 'auditor' && (
          <p className="askrow">
            {!state.data?.requested && <button type="button" className="plain" onClick={() => void ask()}>{t(s ? 'ai.again' : 'ai.ask')}</button>}{' '}
            {state.data?.requested && <button type="button" className="linkish" onClick={() => void state.reload()}>{t('ai.refresh')}</button>}
          </p>
        )}
        {msg && <p className="err" role="alert">{msg}</p>}
      </Loading>
    </section>
  )
}
