// The trace: a gold line that joins the dots of a step list (deck, slides 3 to 7). It only restyles lists that already exist: the state comes
// from what the screen already knows, and the word for it stays in the text, because the line is decoration.
//   done = gold dot, and the line goes on in gold; now = larger gold dot with a navy ring; wait = hollow dot;
//   stop, look, unknown = failed, needs a look or Unknown in the usual status colours; plain = a list without states.
// The gold line ends at the first step that is not done; a later step that is done keeps its gold dot.
import type { HTMLAttributes, ReactNode } from 'react'
import { cx } from './cx'
import s from './TraceSteps.module.css'

export type TraceState = 'done' | 'now' | 'wait' | 'stop' | 'look' | 'unknown' | 'plain'

export function TraceSteps({ as: Tag = 'ol', direction = 'vertical', className, ...rest }: HTMLAttributes<HTMLElement> & {
  as?: 'ol' | 'ul' | 'div'; direction?: 'vertical' | 'horizontal'
}) {
  return <Tag className={cx(s.steps, direction === 'horizontal' && s.across, className)} {...rest} />
}

/** `no`: a number shown inside the dot (screen readers get it from the text, as before). */
export function TraceStep({ as: Tag = 'li', state = 'plain', no, className, children, ...rest }: HTMLAttributes<HTMLElement> & {
  as?: 'li' | 'section'; state?: TraceState; no?: ReactNode
}) {
  return (
    <Tag className={cx(s.step, s[state], no !== undefined && s.numbered, className)} {...rest}>
      <span className={s.dot} aria-hidden="true">{no}</span>
      <div className={s.body}>{children}</div>
    </Tag>
  )
}
