// The report button (F30, F30b; DECISIONS C68, C69). Standalone on purpose: the ordinary Button stays as it is, and no other button
// may glow (written exception to the rule "no gradients, no glow").
// - variant glow: the one important action of a screen, used once: "Generate all reports".
// - variant quiet: table rows. A plain border; the gold ring comes with hover, focus, making and ready, the soft glow only with
//   hover and focus. So at rest one element on the screen glows, also when 25 rows are ready.
// The label says the state in words; the glow only adds to it. All motion is in GlowButton.module.css and stops when the
// system asks for less motion or the tab is not visible.
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { cx } from './cx'
import s from './GlowButton.module.css'

export type GlowState = 'idle' | 'busy' | 'ready' | 'error'

const ICONS: Record<GlowState, string> = {
  idle: 'M5 2.5h6.5l4 4v11H5zM11.5 2.5v4h4M7.8 10.5h5M7.8 13.5h5',
  busy: 'M10 3a7 7 0 1 1-6.6 4.7',
  ready: 'M4 10.5l4 4 8-9',
  error: 'M16 10a6 6 0 1 1-1.8-4.3M16 3v4h-4',
}

/** `look` a = navy with a gold ring (deck theme; the shape is the owner's choice of 24 Dec 2026), b = solid gold. */
export function GlowButton({ state, onClick, look = 'a', variant = 'glow', size = 'default', waiting = false, label, name, say }: {
  state: GlowState; onClick: () => void; look?: 'a' | 'b'; variant?: 'glow' | 'quiet'; size?: 'default' | 'compact'
  /** Asked for, but its turn has not come: the same as busy, without movement. */
  waiting?: boolean
  /** Other words on the button than the usual ones of the state. */
  label?: string
  /** The full name for screen readers, where several of these stand on one page. */
  name?: string
  /** Read out when the state changes; '' = nothing. */
  say?: string
}) {
  const { t } = useTranslation()
  const [hidden, setHidden] = useState(document.hidden)
  useEffect(() => {
    const see = () => setHidden(document.hidden)
    document.addEventListener('visibilitychange', see)
    return () => document.removeEventListener('visibilitychange', see)
  }, [])
  return (
    <span className={s.wrap}>
      <button type="button" className={cx(s.glow, variant === 'quiet' ? s.quiet : s[look], size === 'compact' && s.compact)} data-state={state}
        data-variant={variant} data-size={size} data-waiting={waiting ? '' : undefined} aria-label={name} data-paused={hidden || undefined}
        aria-busy={state === 'busy' || undefined} aria-haspopup="dialog" onClick={onClick}>
        <span className={s.halo} aria-hidden="true" />
        <span className={s.ring} aria-hidden="true" />
        <span className={s.face}>
          <svg viewBox="0 0 20 20" className={s.icon} focusable="false" aria-hidden="true"><path d={ICONS[state]} /></svg>
          <span>{label ?? t(`creport.btn.${state}`)}</span>
        </span>
      </button>
      <span className="sr-only" role="status" aria-live="polite">{say ?? (state === 'idle' ? '' : t(`creport.say.${state}`))}</span>
    </span>
  )
}
