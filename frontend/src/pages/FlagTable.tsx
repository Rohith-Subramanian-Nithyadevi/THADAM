// A list of rule outcomes: the reason, its evidence, and what a person said about each one (PS (h) Human Verification).
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { confirmFlag, type Flag } from '../cases'
import { useLabel, Value } from '../components/CaseBits'
import { useRefusal } from '../components/load'

export default function FlagTable({ flags, name, empty, me, onChanged, onSessionEnded }: {
  flags: Flag[]
  name: string
  empty: string
  me: Me
  onChanged: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const refusal = useRefusal()
  const [open, setOpen] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  // One remark box open at a time; its words go with the next Confirm or Reject on that reason.
  const [writing, setWriting] = useState<string | null>(null)
  const [remark, setRemark] = useState('')
  const mark = async (f: Flag, state: 'confirmed' | 'rejected') => {
    setError(null)
    const words = writing === f.rule_code ? remark.trim() : ''
    const r = await confirmFlag(f.id, state, words || undefined)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    if (words) { setWriting(null); setRemark('') }
    onChanged()
  }
  return (
    <>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="box list">
        {flags.length === 0 && <p className="body pad">{empty}</p>}
        {flags.length > 0 && (
          <table className="flags" aria-label={name}>
            <tbody>
              {flags.map((f) => (
                <tr key={f.rule_code}>
                  <td>
                    <b>{label.pick(f.title_en, f.title_ta)}</b>
                    <div className="wrap why">{label.pick(f.reason_en, f.reason_ta)}</div>
                    <div className="small">
                      {t(`family.${f.family}`, { defaultValue: f.family })}, {t('case.weight', { n: f.weight })} ({f.rule_code})
                    </div>
                    {f.evidence !== null && (
                      <button type="button" className="linkish" aria-expanded={open === f.rule_code}
                        aria-label={t('case.evidence_of', { what: label.pick(f.title_en, f.title_ta) })}
                        onClick={() => setOpen(open === f.rule_code ? null : f.rule_code)}>{t(open === f.rule_code ? 'case.evidence_hide' : 'case.evidence')}</button>
                    )}
                    {open === f.rule_code && <div className="ev"><Value v={f.evidence} /></div>}
                  </td>
                  <td className="flagacts">
                    {f.applicable && f.result !== null && (
                      <div className="small">
                        {f.human
                          ? t(`case.human.${f.human.state}${f.human.current ? '' : '_old'}`, { by: f.human.by })
                          : t('case.human.pending')}
                        {f.human?.remark && <div className="wrap">{t('case.human.remark', { remark: f.human.remark })}</div>}
                      </div>
                    )}
                    {me.role !== 'auditor' && f.applicable && f.result !== null && (
                      <div className="do">
                        {(['confirmed', 'rejected'] as const).map((s) => (
                          <button key={s} type="button" className="mini" aria-pressed={f.human?.current === true && f.human.state === s}
                            aria-label={t(`case.mark.${s}_one`, { what: label.pick(f.title_en, f.title_ta) })}
                            onClick={() => void mark(f, s)}>{t(`case.mark.${s}`)}</button>
                        ))}
                        <button type="button" className="linkish" aria-expanded={writing === f.rule_code}
                          aria-label={t('case.mark.remark_one', { what: label.pick(f.title_en, f.title_ta) })}
                          onClick={() => { setWriting(writing === f.rule_code ? null : f.rule_code); setRemark('') }}>{t('case.mark.remark')}</button>
                        {writing === f.rule_code && (
                          <div>
                            <label htmlFor={`fr-${f.id}`} className="small">{t('case.mark.remark_label')}</label>
                            <input id={`fr-${f.id}`} className="field" maxLength={2000} value={remark} onChange={(e) => setRemark(e.target.value)} />
                          </div>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
