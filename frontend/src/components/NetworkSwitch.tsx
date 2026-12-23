// The Offline / Lab / Online switch on System health (C54, C64). Lab data is shown only in Lab mode.
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { switchNetwork, type Me, type NetworkMode } from '../api'

interface Props {
  me: Me
  mode: NetworkMode | null
  onSwitched: (mode: NetworkMode) => void
  onSessionEnded: () => void
}

const CHOICES = ['offline', 'lab', 'online'] as const

export default function NetworkSwitch({ me, mode, onSwitched, onSessionEnded }: Props) {
  const { t } = useTranslation()
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  const sending = useRef(false) // a second press before the first is answered does nothing
  const seeOnly = me.role === 'auditor'
  const off = mode === null || seeOnly || busy

  const text = mode === null ? 'unknown_text' : `${mode}_text`

  const press = async (to: (typeof CHOICES)[number]) => {
    if (off || sending.current || to === mode) return
    sending.current = true
    setBusy(true)
    setFailed(false)
    const r = await switchNetwork(to)
    sending.current = false
    setBusy(false)
    if (r.kind === 'ok') onSwitched(r.value.network_mode)
    else if (r.kind === 'signed_out') onSessionEnded()
    else setFailed(true)
  }

  return (
    <section className="box net" aria-labelledby="net-title">
      <h2 id="net-title">{t('health.net.title')}</h2>
      <div className="lang" role="group" aria-labelledby="net-title">
        {CHOICES.map((c) => (
          // aria-disabled, not disabled: keyboard focus stays on the button while the answer is on its way.
          <button key={c} type="button" aria-pressed={mode === c} aria-disabled={off} onClick={() => void press(c)}>
            {t(`health.net.${c}`)}
          </button>
        ))}
      </div>
      <div className="grow">
        <p role="status">{t(`health.net.${text}`)}{seeOnly && <> {t('health.net.see_only')}</>}</p>
        {failed && <p className="err" role="alert">{t('health.net.failed')}</p>}
      </div>
    </section>
  )
}
