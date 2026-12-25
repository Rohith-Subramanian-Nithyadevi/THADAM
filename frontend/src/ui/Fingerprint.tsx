// THADAM's sign: a fingerprint in which one ridge is the trace (deck, slide 1). The shapes are the owner's own drawing; do not redraw them.
// Used on Sign in, at the head of the menu and in EmptyState, and nowhere else. Always hidden from screen readers, never clickable,
// and never beside a field like a sensor: nobody signs in to THADAM with a finger.
import { cx } from './cx'
import s from './Fingerprint.module.css'

const RIDGES = [
  'M130 150V275', 'M118 275V150A12 12 0 0 1 142 150V190', 'M142 207.5V275', 'M106 197.5V150A24 24 0 0 1 154 150V275', 'M106 215V275',
  'M94 275V150A36 36 0 0 1 130.6 114', 'M145.2 117.3A36 36 0 0 1 166 150V275', 'M82 275V150A48 48 0 0 1 178 150V275',
  'M58 210V150A72 72 0 0 1 202 150V183.7', 'M58 227.5V275', 'M46 275V150A84 84 0 0 1 97.5 72.5', 'M113.9 67.5A84 84 0 0 1 214 150V183.7',
  'M34 275V150A96 96 0 0 1 226 150V183.7', 'M22 172.5V150A108 108 0 0 1 238 150V183.7', 'M22 190V275', 'M10 275V150A120 120 0 0 1 175 38.8',
  'M191.5 46.8A120 120 0 0 1 250 150', 'M190 211.3V275M202 211.3V275M214 211.3V275M226 211.3V275M238 211.3V275',
]

/** `full`: the whole print, cropped at the bottom and right, where the gold line runs out. `mark`: a few ridges, clear at 28 to 32 px.
 * `quiet`: pale ridges for a light ground. `draw`: the gold line draws itself once. */
export function Fingerprint({ variant, quiet = false, draw = false, className }: {
  variant: 'full' | 'mark'; quiet?: boolean; draw?: boolean; className?: string
}) {
  if (variant === 'mark') {
    return (
      <svg viewBox="0 0 32 32" className={cx(s.print, s.mark, className)} aria-hidden="true" focusable="false">
        <rect width="32" height="32" rx="6" className={s.ground} />
        <path className={s.markRidge} d="M16 16V26.5" />
        <path className={s.markRidge} d="M5.5 26.5V16A10.5 10.5 0 0 1 26.5 16" />
        <path className={s.markTrace} d="M10.7 26.5V16A5.3 5.3 0 0 1 21.3 16V18.6Q21.3 21.6 24.3 21.6H27" />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 260 270" preserveAspectRatio="xMaxYMax meet" className={cx(s.print, quiet && s.quiet, className)} aria-hidden="true" focusable="false">
      {RIDGES.map((d) => <path key={d} className={s.ridge} d={d} />)}
      <path className={cx(s.trace, draw && s.draw)} pathLength={1} d="M70 275V150A60 60 0 0 1 190 150V185.6Q190 197.6 202 197.6H265" />
    </svg>
  )
}
