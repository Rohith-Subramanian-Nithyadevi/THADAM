// F19: the Website Risk Profile, PS (i): all 37 parameters with the PS words, four families. "Unknown" is never "not found".
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { getRiskProfile, type ParameterState } from '../cases'
import { useLabel } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'

const BADGE: Record<ParameterState, string> = { found: 'st-down', not_found: 'st-ok', unknown: 'st-unknown', not_applicable: 'st-unknown' }
const STATES: ParameterState[] = ['found', 'not_found', 'unknown', 'not_applicable']

export default function RiskProfileTable({ site, onSessionEnded }: { site: number; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const state = useLoad(useCallback(() => getRiskProfile(site), [site]), onSessionEnded)
  const p = state.data
  return (
    <Loading state={state}>
      {p && (
        <>
          <p className="small">{STATES.map((s) => `${t(`profile.state.${s}`)}: ${p.counts[s]}`).join(' · ')}</p>
          {p.families.map((f) => {
            const name = label.pick(f.name, f.name_ta)
            return (
              <section key={f.family}>
                <h2 className="part">{name}</h2>
                <div className="box list">
                  <table aria-label={name}>
                    <tbody>{f.parameters.map((x) => (
                      <tr key={x.name}>
                        <th scope="row">{label.pick(x.name, x.name_ta)}<div className="small">{x.rules.join(', ')}</div></th>
                        <td><span className={`badge ${BADGE[x.state]}`}>{t(`profile.state.${x.state}`)}</span></td>
                        <td>{x.reasons.map((r, i) => <div key={i} className="wrap">{label.pick(r.en, r.ta)}</div>)}</td>
                      </tr>))}</tbody>
                  </table>
                </div>
              </section>
            )
          })}
        </>
      )}
    </Loading>
  )
}
