// F28: on the case view, ask the AI investigator to look around (Analyst, Reviewer) and read every step it took.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { askInvestigator, listInvestigations, resultText } from '../investigator'
import { when } from '../components/CaseBits'
import { useLoad, useRefusal } from '../components/load'

// `level`: the heading level that fits where the box sits (Stage 8: on the website profile's Domain tab it follows the
// page's h1 directly, so it is an h2 there; inside the Case view's Domain part it stays an h3).
export default function InvestigatorBox({ site, me, onSessionEnded, level = 3 }: { site: number; me: Me; onSessionEnded: () => void; level?: 2 | 3 }) {
  const Heading = level === 2 ? 'h2' : 'h3'
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => listInvestigations(site), [site]), onSessionEnded)
  const refusal = useRefusal()
  const [error, setError] = useState<string | null>(null)
  if (state.loading || state.error) return null
  const officer = me.role === 'analyst' || me.role === 'reviewer'
  const last = state.data?.investigations[0]
  const open = last && (last.status === 'queued' || last.status === 'running')
  const ask = async () => {
    setError(null)
    const r = await askInvestigator(site)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    void state.reload()
  }
  return (
    <div className="box inset">
      <Heading>{t('inv.title')}</Heading>
      <p className="small">{t('inv.what')}</p>
      {officer && !open && <p><button type="button" className="plain" onClick={() => void ask()}>{t('inv.ask')}</button></p>}
      {error && <p className="err" role="alert">{error}</p>}
      {last && (
        <>
          <p>{t(`inv.status.${last.status}`)} · {t('inv.by', { who: last.requested_by, at: when(last.requested_at) })}
            {open && <> · <button type="button" className="linkish" onClick={() => void state.reload()}>{t('inv.refresh')}</button></>}</p>
          {last.notes && <><h4>{t('inv.notes')}</h4><p className="what">{last.notes}</p></>}
          {last.stop_reason && <p>{last.stop_reason}</p>}
          {last.steps.length > 0 && (
            <details className="fold">
              <summary>{t('inv.trace', { n: last.steps.length, max: last.max_steps })}</summary>
              <div className="xscroll"><table aria-label={t('inv.trace_table')}>
                <thead><tr><th scope="col">#</th><th scope="col">{t('inv.col.step')}</th><th scope="col">{t('inv.col.reason')}</th><th scope="col">{t('inv.col.result')}</th></tr></thead>
                <tbody>{last.steps.map((s) => (
                  <tr key={s.n}>
                    <td>{s.n}</td>
                    <td>{s.kind === 'tool' ? <span className="mono">{s.tool}({s.argument})</span> : t(`inv.kind.${s.kind}`)}{s.kind === 'refused' && <> <span className="mono">{s.tool}</span></>}</td>
                    <td>{s.reason}</td>
                    <td className="small">{resultText(s.result, t('inv.none'))}</td>
                  </tr>))}</tbody>
              </table></div>
              <p className="small">{t('inv.model', { model: last.model ?? '-', prompt: last.prompt_version ?? '-' })}</p>
            </details>
          )}
        </>
      )}
    </div>
  )
}
