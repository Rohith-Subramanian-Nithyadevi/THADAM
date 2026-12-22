// The "i" button: explanations stay one press away instead of filling the page. Press it to read, press again, press
// Escape or press anywhere else to close. Warnings an officer must see before acting are never put in here.
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { Badge } from './Badge'
import s from './Info.module.css'

const WIDTH = 380
const EDGE = 12

export function Info({ about, children }: { about: string; children: ReactNode }) {
  const { t } = useTranslation()
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const card = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState({ left: 0, top: 0 })

  useLayoutEffect(() => {
    if (!open || !button.current || !card.current) return
    const b = button.current.getBoundingClientRect()
    const c = card.current.getBoundingClientRect()
    const below = b.bottom + 8
    setAt({
      left: Math.max(EDGE, Math.min(b.left - 12, window.innerWidth - c.width - EDGE)),
      top: below + c.height > window.innerHeight - EDGE ? Math.max(EDGE, b.top - c.height - 8) : below,
    })
  }, [open])

  useEffect(() => {
    if (!open) return
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); button.current?.focus() } }
    const press = (e: PointerEvent) => {
      if (!card.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false)
    }
    const scroll = () => setOpen(false)
    document.addEventListener('keydown', key)
    document.addEventListener('pointerdown', press)
    window.addEventListener('resize', scroll)
    document.addEventListener('scroll', scroll, true)
    return () => {
      document.removeEventListener('keydown', key)
      document.removeEventListener('pointerdown', press)
      window.removeEventListener('resize', scroll)
      document.removeEventListener('scroll', scroll, true)
    }
  }, [open])

  return (
    <>
      <button ref={button} type="button" className={s.i} aria-expanded={open} aria-describedby={open ? id : undefined}
        aria-label={t('ui.info', { about })} onClick={() => setOpen((o) => !o)}><span aria-hidden="true">i</span></button>
      {open && createPortal(
        <div ref={card} id={id} role="note" className={s.card} style={{ ...at, maxWidth: WIDTH }}>{children}</div>, document.body)}
    </>
  )
}

/** The top of every page: title, its "i", and what can be done on the right. `tag` is a label that must stay in view. */
export function PageHead({ title, info, tag, children }: { title: string; info: ReactNode[]; tag?: string; children?: ReactNode }) {
  return (
    <div className={s.head}>
      <h1>{title}</h1>
      <Info about={title}>{info.filter(Boolean).map((x, n) => <p key={n}>{x}</p>)}</Info>
      {tag && <Badge tone="unknown">{tag}</Badge>}
      {children && <div className={s.acts}>{children}</div>}
    </div>
  )
}

/** A section title with its "i". The heading itself is passed in, so its level and id stay as they were. */
export function WithInfo({ about, info, children }: { about: string; info: ReactNode; children: ReactNode }) {
  return <div className={s.with}>{children}<Info about={about}><p>{info}</p></Info></div>
}
