// F18: the payment risk panel, PS (h). Eleven parameters with the PS words, the reason for each flag, and what was read
// on the page. "Unknown" is never shown as "No". Nothing here is a link to the website.
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { getPayment, type PayParameter } from '../cases'
import { useLabel, when } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'
import FlagTable from './FlagTable'

const BAD = ['anonymous', 'suspicious', 'illegal_gateway']

export default function PaymentTab({ site, me, onChanged, onSessionEnded }: {
  site: number
  me: Me
  onChanged: () => void
  onSessionEnded: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const state = useLoad(useCallback(() => getPayment(site), [site]), onSessionEnded)
  const p = state.data
  const found = (p?.flags ?? []).filter((f) => f.applicable && f.result === true)
  const word = (v: string) => t(`payment.value.${v}`, { defaultValue: v })
  const value = (x: PayParameter) => {
    if (x.code === 'explanation') return found.length ? t('payment.below', { n: found.length }) : t(p?.analysed ? 'payment.no_flag' : 'payment.not_analysed')
    const text = x.value.split(' / ').map(word).join(' / ')
    const badge = x.value === 'Unknown' || x.value === 'Requires Verification' ? 'st-unknown'
      : BAD.includes(x.code) ? (x.value === 'Yes' ? 'st-down' : 'st-pending') : null
    return (
      <>
        {badge ? <span className={`badge ${badge}`}>{text}</span> : <b>{text}</b>}
        {x.detail.length > 0 && <div className="small wrap">{x.detail.join(', ')}</div>}
      </>
    )
  }
  return (
    <section aria-label={t('payment.title')}>
      <Loading state={state}>
        {p && (
          <>
            <p className="small">
              {p.at ? t('payment.read_at', { when: when(p.at) }) : t('payment.not_analysed')}{' '}
              <a href={`/api/v1/websites/${site}/payment.csv`} download>{t('payment.csv')}</a>
            </p>
            {p.problems && <p className="warn2">{t('payment.problem', { what: p.problems })}</p>}
            <div className="box list">
              <table aria-label={t('payment.title')}>
                <tbody>{p.parameters.map((x) => (
                  <tr key={x.code}><th scope="row">{t(`payment.p.${x.code}`, { defaultValue: x.name })}</th><td>{value(x)}</td></tr>))}</tbody>
              </table>
            </div>
            <h2 className="part">{t('payment.flags')}</h2>
            <FlagTable flags={found} name={t('payment.flags')} empty={t(p.analysed ? 'payment.no_flag' : 'payment.not_analysed')} me={me}
              onChanged={() => { void state.reload(); onChanged() }} onSessionEnded={onSessionEnded} />
            <h2 className="part">{t('payment.seen')}</h2>
            <div className="box list">
              {p.findings.length === 0 ? <p className="body pad">{t(p.analysed ? 'payment.seen_none' : 'payment.not_analysed')}</p> : (
                <table aria-label={t('payment.seen')}>
                  <thead><tr>
                    <th scope="col">{t('payment.mode')}</th><th scope="col">{t('payment.what')}</th>
                    <th scope="col">{t('payment.how')}</th><th scope="col">{t('case.evidence')}</th></tr></thead>
                  <tbody>{p.findings.map((f, i) => (
                    <tr key={i}>
                      <td>{label.pick(f.mode_label.en, f.mode_label.ta)}</td>
                      <td>
                        <div className="mono wrap">{f.value ?? f.gateway_domain ?? f.quote ?? '–'}</div>
                        {f.beneficiary && <div className="wrap">{t('payment.to', { who: f.beneficiary })}</div>}
                        {f.gateway_domain && <div className="small">{f.gateway_name ?? t('payment.gateway_unknown')}</div>}
                      </td>
                      <td>{t(`payment.by.${f.extractor}`, { defaultValue: f.extractor })}
                        {f.extractor === 'ocr' && f.confidence && <div className="small">{t('payment.sure', { pct: Math.round(Number(f.confidence) * 100) })}</div>}</td>
                      <td><a href={`/api/v1/blobs/${f.evidence_sha256}`} target="_blank" rel="noreferrer"
                        aria-label={t('payment.file_of', { what: f.value ?? f.mode_label.en })}>{t('payment.file')}</a></td>
                    </tr>))}</tbody>
                </table>
              )}
            </div>
            {p.links.length > 0 && (
              <>
                <h2 className="part">{t('payment.links')}</h2>
                <ul className="box vals pad">{p.links.map((x) => (
                  <li key={x.url}><span className="mono wrap">{x.url}</span>{' '}
                    {x.landed_host ? t('payment.led_to', { host: x.landed_host }) : t('payment.led_unknown')}
                    {x.gateway && ` (${x.gateway})`}
                    {x.landed_suspicious.length > 0 && <> · <b>{x.landed_suspicious.map((s) => t(`status_label.${s}`, { defaultValue: s.replace(/_/g, ' ') })).join(', ')}</b></>}</li>))}</ul>
              </>
            )}
            <p className="small">{t('payment.note')}</p>
          </>
        )}
      </Loading>
    </section>
  )
}
