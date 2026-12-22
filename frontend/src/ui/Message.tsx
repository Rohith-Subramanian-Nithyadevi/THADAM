// Inline messages (C50 e): a mark + a sentence, never colour alone. Errors and warnings are announced (role=alert),
// success and information politely (role=status).
import type { ReactNode } from 'react'
import { cx } from './cx'
import { Icon, type IconName } from './Icon'
import s from './Message.module.css'

export type MessageTone = 'error' | 'warning' | 'success' | 'info'
const ICON: Record<MessageTone, IconName> = { error: 'cross', warning: 'warn', success: 'check', info: 'info' }

export function Message({ tone, children, action }: { tone: MessageTone; children: ReactNode; action?: ReactNode }) {
  const urgent = tone === 'error' || tone === 'warning'
  return (
    <div className={cx(s.msg, s[tone])} role={urgent ? 'alert' : 'status'}>
      <span className={s.mark}><Icon name={ICON[tone]} size={14} /></span>
      <div className={s.body}>{children}{action && <> {action}</>}</div>
    </div>
  )
}
