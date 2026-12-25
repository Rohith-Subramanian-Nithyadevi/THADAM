// A status label. One shape and size everywhere; the word carries the meaning, the colour only repeats it.
import type { ReactNode } from 'react'
import { cx } from './cx'
import s from './Badge.module.css'

export type Tone = 'ok' | 'bad' | 'unknown' | 'wait' | 'warn' | 'medium' | 'neutral'
export type Family = 'review' | 'status' | 'outcome' | 'plain'

export function Badge({ tone = 'neutral', children, title }: {
  tone?: Tone
  /** Kept for callers; every family now has the same shape. */
  family?: Family
  children: ReactNode
  title?: string
}) {
  return <span className={cx(s.badge, s[tone])} title={title}>{children}</span>
}
