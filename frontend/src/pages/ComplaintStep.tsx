// One numbered step of a complaint. The number is real order: read, see what was found, see the check, decide.
// These four have no "done" of their own, so every dot of the trace looks the same.
import type { ReactNode } from 'react'
import { TraceStep } from '../ui/TraceSteps'
import s from './Complaints.module.css'

export function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <TraceStep as="section" no={n} className={s.step} id={`step-${n}`} aria-labelledby={`step-${n}-t`}>
      <h2 id={`step-${n}-t`} className={s.stepTitle}>{title}</h2>
      <div className={s.stepBody}>{children}</div>
    </TraceStep>
  )
}
