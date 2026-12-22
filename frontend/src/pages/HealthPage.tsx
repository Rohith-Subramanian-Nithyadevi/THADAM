import { useTranslation } from 'react-i18next'
import type { HealthResult, Me, NetworkMode, Part, PartStatus } from '../api'
import NetworkSwitch from '../components/NetworkSwitch'

interface Props {
  me: Me
  loading: boolean
  result: HealthResult | null
  onCheck: () => void
  onSwitched: (mode: NetworkMode) => void
  onSessionEnded: () => void
}

function Badge({ status }: { status: PartStatus }) {
  const { t } = useTranslation()
  return <span className={`badge st-${status}`}>{t(`status.${status}`)}</span>
}

function useReason() {
  const { t, i18n } = useTranslation()
  return (part: Part) => {
    const key = `health.reason.${part.reason_code}`
    // Unknown codes (for example from a newer server) get a safe sentence, never the raw code.
    return i18n.exists(key, part.params) ? t(key, part.params) : t('health.reason.unknown_code')
  }
}

export default function HealthPage({ me, loading, result, onCheck, onSwitched, onSessionEnded }: Props) {
  const { t, i18n } = useTranslation()
  const reason = useReason()
  const answer = !loading && result?.kind === 'answer' ? result.body : null
  const unreachable = !loading && result?.kind === 'unreachable'

  const checkedAt = answer
    ? new Date(answer.checked_at).toLocaleTimeString('en-GB', { hour12: false })
    : null

  return (
    <>
      <h1>{t('health.title')}</h1>
      <p className="what">{t('health.what')}</p>
      <p className="next">{t('health.next')}</p>

      <div className="box overall" role="status" aria-label={t('health.overall_label')}>
        {loading && <span className="grow">{t('health.loading')}</span>}
        {answer && (
          <>
            <Badge status={answer.status === 'ok' ? 'ok' : 'down'} />
            <span className="grow">{t(answer.status === 'ok' ? 'health.overall_ok' : 'health.overall_degraded')}</span>
            <span className="time">{t('health.checked_at', { time: checkedAt })}</span>
          </>
        )}
        {unreachable && (
          <>
            <Badge status="unknown" />
            <span className="grow">{t('health.overall_unreachable')}</span>
          </>
        )}
        {/* aria-disabled, not disabled: a disabled button loses keyboard focus while checking. */}
        <button
          className="act"
          type="button"
          aria-disabled={loading}
          onClick={() => {
            if (!loading) onCheck()
          }}
        >
          {loading ? t('health.checking') : t('health.check_again')}
        </button>
      </div>

      {answer && (
        <>
          <NetworkSwitch me={me} mode={answer.network_mode} setting={answer.network_setting} onSwitched={onSwitched}
            onSessionEnded={onSessionEnded} />
          {/* "list": the table scrolls inside its own box on a phone, not the page (Stage 8, 360 px). */}
          <div className="box list">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('health.col_part')}</th>
                  <th scope="col">{t('health.col_status')}</th>
                  <th scope="col">{t('health.col_meaning')}</th>
                </tr>
              </thead>
              <tbody>
                {answer.components.map((part) => (
                  <tr key={part.name}>
                    <td className="part">
                      {i18n.exists(`health.part.${part.name}`) ? t(`health.part.${part.name}`) : t('health.part.other')}
                    </td>
                    <td className="st">
                      <Badge status={part.status} />
                    </td>
                    <td>{reason(part)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="legend">{t('health.legend')}</p>
        </>
      )}
    </>
  )
}
