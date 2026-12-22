// Buttons (C50 a): primary (solid navy), secondary (outlined), tonal, text. A busy button keeps focus and says it is
// busy (aria-disabled) instead of disappearing; a press while busy does nothing.
import type { ButtonHTMLAttributes, MouseEvent, ReactNode } from 'react'
import { cx } from './cx'
import s from './Button.module.css'

export type ButtonKind = 'primary' | 'secondary' | 'tonal' | 'text'

type Props = Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'type'> & {
  kind?: ButtonKind
  size?: 'md' | 'sm'
  busy?: boolean
  type?: 'button' | 'submit'
  children: ReactNode
}

export function Button({ kind = 'secondary', size = 'md', busy = false, type = 'button', className, onClick, children, ...rest }: Props) {
  const click = (e: MouseEvent<HTMLButtonElement>) => {
    if (busy) {
      e.preventDefault()
      return
    }
    onClick?.(e)
  }
  return (
    <button type={type} className={cx(s.btn, s[kind], size === 'sm' && s.sm, className)} aria-disabled={busy || undefined}
      aria-busy={busy || undefined} onClick={click} {...rest}>
      {children}
    </button>
  )
}
