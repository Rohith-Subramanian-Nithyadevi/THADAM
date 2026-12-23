// F21: the consolidated record, PS section C: 24 fields with the PS names, as they are exported. Text only, no links.
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { getOutput } from '../cases'
import { PsField, useLabel } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'

export default function OutputTab({ record, onSessionEnded }: { record: number; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const state = useLoad(useCallback(() => getOutput(record), [record]), onSessionEnded)
  const o = state.data
  return (
    <section aria-label={t('output.title')}>
      <Loading state={state}>
        {o && (
          <>
            <p className="small">{t('output.what')}{' '}
              <a href={`/api/v1/output-records.csv?record_id=${record}`} download>{t('output.csv')}</a>{' · '}
              <a href={`/api/v1/output-records.xlsx?record_id=${record}`} download>{t('output.xlsx')}</a></p>
            <p><b>{t('output.advice')} {t(`output.action.${o.action.value}`, { defaultValue: o.action.value })}</b>{' '}
              <span className="small">{label.pick(o.action.reason, o.action.reason_ta ?? o.action.reason)} {t('output.person')}</span></p>
            <div className="box list">
              <table aria-label={t('output.title')}>
                <tbody>{o.fields.map((f) => (
                  <tr key={f.name}><th scope="row"><PsField name={f.name} /></th><td className="wrap">{f.value || '–'}</td></tr>))}</tbody>
              </table>
            </div>
          </>
        )}
      </Loading>
    </section>
  )
}
