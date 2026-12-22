// One numbered step of a complaint. The number is real order: read, see what was found, see the check, decide.
import type { ReactNode } from 'react'
import s from './Complaints.module.css'

export function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section className={s.step} id={`step-${n}`} aria-labelledby={`step-${n}-t`}>
      <span className={s.no} aria-hidden="true">{n}</span>
      <h2 id={`step-${n}-t`} className={s.stepTitle}>{title}</h2>
      <div className={s.stepBody}>{children}</div>
    </section>
  )
}
