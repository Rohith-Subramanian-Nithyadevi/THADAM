// A dialog on top of the page, on the browser's own <dialog>: the page behind cannot be reached, Escape closes it and the focus
// goes back to the button that opened it. Tab goes round inside it (the browser alone would let it leave to the address bar).
import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon } from './Icon'
import s from './Dialog.module.css'

const REACH = 'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]'

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { t } = useTranslation()
  const box = useRef<HTMLDialogElement>(null)
  const id = useId()
  const last = useRef<Element | null>(null)
  useEffect(() => {
    const from = document.activeElement as HTMLElement | null
    const el = box.current!
    el.showModal()
    el.querySelector<HTMLElement>('h2')?.focus()
    return () => {
      el.close()
      from?.focus()
    }
  }, [])
  // The control that had the focus may be gone with the next step ("Make" becomes progress): stay in the dialog, at its title.
  useEffect(() => {
    if (last.current && !last.current.isConnected) box.current!.querySelector<HTMLElement>('h2')?.focus({ preventScroll: true })
  })
  const key = (e: KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      onClose()
    }
    if (e.key !== 'Tab') return
    const all = [...box.current!.querySelectorAll<HTMLElement>(REACH)]
    const at = all.indexOf(document.activeElement as HTMLElement)
    if (e.shiftKey ? at <= 0 : at === all.length - 1) {
      e.preventDefault()
      all[e.shiftKey ? all.length - 1 : 0]?.focus()
    }
  }
  return (
    <dialog ref={box} className={s.box} aria-labelledby={id} aria-modal="true" onKeyDown={key}
      onFocus={(e) => { last.current = e.target }}
      onCancel={(e) => { e.preventDefault(); onClose() }}>
      <div className={s.head}>
        <h2 id={id} tabIndex={-1}>{title}</h2>
        <button type="button" className={s.close} onClick={onClose} aria-label={t('ui.dialog.close')}><Icon name="cross" size={18} /></button>
      </div>
      <div className={s.body}>{children}</div>
    </dialog>
  )
}
