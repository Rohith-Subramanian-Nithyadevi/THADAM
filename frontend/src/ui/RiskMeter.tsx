// Risk meter (Stage 2 design §6.3): four segments + the level in words + percentage and how much could be checked.
// Never colour alone. "Not scored yet" and "Not enough data" are said in words and are never drawn as Low.
// The score is advice from fixed rules; the officer decides.
import { useTranslation } from 'react-i18next'
import type { ScoreNumbers } from '../cases'
import { cx } from './cx'
import s from './RiskMeter.module.css'

const FILLED = { low: 1, medium: 2, high: 3, critical: 4 } as const

export function RiskMeter({ score, compact = false }: { score: ScoreNumbers | null; compact?: boolean }) {
  const { t } = useTranslation()
  const none = !score ? 'not_scored' : score.red_flag_pct === null && !score.level ? 'not_enough' : !score.level ? 'no_level' : null
  const level = none ? null : score!.level!
  const word = none ? t(`risk.${none}`) : t(`risk.level.${level}`)
  const pct = score && score.red_flag_pct !== null ? score.pct_label : null
  const cov = score && score.coverage_pct !== null ? `${score.coverage_pct}%` : null
  const detail = pct ? t('ui.risk.detail', { pct, cov: cov ?? '–' }) : null
  const filled = level ? FILLED[level] : 0
  return (
    <span className={cx(s.meter, compact && s.compact)} role="img"
      aria-label={detail ? t('ui.risk.name', { word, detail }) : t('ui.risk.name_only', { word })}>
      <span className={cx(s.cells, s[level ?? 'none'], none === 'not_scored' && s.dotted)} aria-hidden="true">
        {[1, 2, 3, 4].map((i) => <span key={i} className={i <= filled ? s.on : s.off} />)}
      </span>
      <span className={cx(s.word, s[`w_${level ?? 'none'}`])} aria-hidden="true">{word}</span>
      {detail && <span className={s.detail} aria-hidden="true">{detail}</span>}
    </span>
  )
}
