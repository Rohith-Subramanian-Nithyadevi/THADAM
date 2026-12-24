// The one glowing button of THADAM: "Generate report" on a complaint (F30, DECISIONS C68). Standalone on purpose: the ordinary
// Button stays as it is, and no other button may glow (written exception to the rule "no gradients, no glow").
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

/** `look` a = graphite with an amber ring (the owner's choice, 24 Dec 2026), b = solid amber. */
export function GlowButton({ state, onClick, look = 'a' }: { state: GlowState; onClick: () => void; look?: 'a' | 'b' }) {
  const { t } = useTranslation()
  const [hidden, setHidden] = useState(document.hidden)
  useEffect(() => {
    const see = () => setHidden(document.hidden)
    document.addEventListener('visibilitychange', see)
    return () => document.removeEventListener('visibilitychange', see)
  }, [])
  return (
    <span className={s.wrap}>
      <button type="button" className={cx(s.glow, s[look])} data-state={state} data-paused={hidden || undefined}
        aria-busy={state === 'busy' || undefined} aria-haspopup="dialog" onClick={onClick}>
        <span className={s.halo} aria-hidden="true" />
        <span className={s.ring} aria-hidden="true" />
        <span className={s.face}>
          <svg viewBox="0 0 20 20" className={s.icon} focusable="false" aria-hidden="true"><path d={ICONS[state]} /></svg>
          <span>{t(`creport.btn.${state}`)}</span>
        </span>
      </button>
      <span className="sr-only" role="status" aria-live="polite">{state === 'idle' ? '' : t(`creport.say.${state}`)}</span>
    </span>
  )
}
