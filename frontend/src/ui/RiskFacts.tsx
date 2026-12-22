// The numbers behind a risk level, once, on the page of one website or one case. Lists show only the label (LevelBadge):
// one word, no bars and no percentage beside it. "Not scored yet" is said in words and never looks like Low.
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { ScoreNumbers } from '../cases'
import { LevelBadge } from '../components/CaseBits'
import s from './RiskFacts.module.css'

export function RiskFacts({ score, children }: { score: ScoreNumbers | null; children?: ReactNode }) {
  const { t } = useTranslation()
  return (
    <dl className={s.facts}>
      <Fact label={t('ui.risk.level')}><LevelBadge score={score} /></Fact>
      {score && score.red_flag_pct !== null && <Fact label={t('ui.risk.score')}>{score.pct_label}</Fact>}
      {score && <Fact label={t('ui.risk.flags')}>{score.red_flags}</Fact>}
      {score && (
        <Fact label={t('ui.risk.checked')} note={score.coverage_pct === null ? undefined : t('ui.risk.weight', { pct: score.coverage_pct })}>
          {t('ui.risk.of', { a: score.evaluated_criteria, b: score.applicable_criteria })}
        </Fact>
      )}
      {children}
    </dl>
  )
}

export function Fact({ label, note, children }: { label: string; note?: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children}{note && <span className={s.note}>{note}</span>}</dd></div>
}
