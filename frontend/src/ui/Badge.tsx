// Status words (Stage 2 design §6.4). Each status family has its own shape, so two badges side by side are never
// confused: review state = pill, intelligence status = square tag, visit outcome = outlined. The word carries the
// meaning; the colour only repeats it.
import type { ReactNode } from 'react'
import { cx } from './cx'
import s from './Badge.module.css'

export type Tone = 'ok' | 'bad' | 'unknown' | 'wait' | 'warn' | 'neutral'
export type Family = 'review' | 'status' | 'outcome' | 'plain'

export function Badge({ tone = 'neutral', family = 'plain', children, title }: {
  tone?: Tone
  family?: Family
  children: ReactNode
  title?: string
}) {
  return <span className={cx(s.badge, s[family], s[tone])} title={title}>{children}</span>
}
