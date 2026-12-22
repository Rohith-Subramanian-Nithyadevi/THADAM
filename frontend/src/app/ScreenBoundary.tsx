// Stage 8: screens are loaded when first opened (React.lazy, same-origin files, CSP-safe). If a screen's file cannot be
// loaded (for example THADAM was updated while this page was open, so the old file name is gone) or the screen fails
// while drawing, the officer sees one plain sentence and a Reload button instead of a blank page. The menu stays usable.
import { Component, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '../ui/Button'
import { Message } from '../ui/Message'

function Failed() {
  const { t } = useTranslation()
  return (
    <Message tone="error" action={<Button kind="text" size="sm" onClick={() => window.location.reload()}>{t('ui.state.reload')}</Button>}>
      {t('ui.state.screen_failed')}
    </Message>
  )
}

export class ScreenBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? <Failed /> : this.props.children
  }
}
