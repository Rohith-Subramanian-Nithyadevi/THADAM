import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { login, sendCode, type Me } from '../api'

export type Notice = 'session_ended' | 'unreachable' | null

type Step = { step: 'password' } | { step: 'code' } | { step: 'enrol'; key: string; account: string }

type Message =
  | 'err_empty' | 'err_wrong' | 'err_locked' | 'err_code' | 'err_restart' | 'err_code_empty' | 'session_ended'
  | 'unreachable' | null

interface Props {
  notice: Notice
  onSignedIn: (me: Me) => void
}

// The setup key and account name come from the otpauth:// link the server sends after the right password.
function readSetupLink(uri: string): { key: string; account: string } | null {
  try {
    const u = new URL(uri)
    const secret = (u.searchParams.get('secret') ?? '').toUpperCase()
    if (!/^[A-Z2-7]{16,}$/.test(secret)) return null
    const label = decodeURIComponent(u.pathname.replace(/^\/+/, ''))
    return { key: secret.match(/.{1,4}/g)!.join(' '), account: label.replace(':', ': ') }
  } catch {
    return null
  }
}

export default function SignIn({ notice, onSignedIn }: Props) {
  const { t } = useTranslation()
  const [step, setStep] = useState<Step>({ step: 'password' })
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<Message>(notice)
  const firstField = useRef<HTMLInputElement>(null)

  // Each step starts with the cursor in its first box.
  useEffect(() => {
    firstField.current?.focus()
  }, [step])

  const restart = (why: Message) => {
    setStep({ step: 'password' })
    setPassword('')
    setCode('')
    setMessage(why)
  }

  const submitPassword = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    if (!username.trim() || !password) return setMessage('err_empty')
    setBusy(true)
    const r = await login(username.trim(), password)
    setBusy(false)
    setPassword('')
    setShowPw(false)
    if (r.kind === 'totp') {
      setMessage(null)
      setStep({ step: 'code' })
    } else if (r.kind === 'enrol') {
      const link = readSetupLink(r.uri)
      if (!link) return setMessage('unreachable')
      setMessage(null)
      setStep({ step: 'enrol', ...link })
    } else {
      setMessage(r.kind === 'wrong' ? 'err_wrong' : r.kind === 'locked' ? 'err_locked' : 'unreachable')
    }
  }

  const submitCode = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    const digits = code.replace(/\D/g, '')
    if (digits.length !== 6) return setMessage('err_code_empty')
    setBusy(true)
    const r = await sendCode(digits)
    setBusy(false)
    setCode('')
    if (r.kind === 'in') return onSignedIn(r.me)
    if (r.kind === 'wrong') return setMessage('err_code')
    if (r.kind === 'restart') return restart('err_restart')
    if (r.kind === 'locked') return restart('err_locked')
    setMessage('unreachable')
  }

  const alert = message && (
    <p className="err" role="alert">
      {message === 'unreachable' ? t('health.overall_unreachable') : t(`auth.${message}`)}
    </p>
  )

  if (step.step === 'password') {
    return (
      <form className="box card" onSubmit={(e) => void submitPassword(e)} noValidate>
        <h1>{t('auth.title')}</h1>
        <p className="what">{t('auth.what')}</p>
        <label htmlFor="si-user">{t('auth.username')}</label>
        <input id="si-user" ref={firstField} className="field" autoComplete="username" value={username}
          onChange={(e) => setUsername(e.target.value)} maxLength={64} />
        <label htmlFor="si-pw">{t('auth.password')}</label>
        <div className="pw">
          <input id="si-pw" className="field" type={showPw ? 'text' : 'password'} autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} maxLength={1024} />
          <button type="button" className="show" aria-controls="si-pw" aria-pressed={showPw}
            aria-label={showPw ? t('auth.hide_password') : t('auth.show_password')} onClick={() => setShowPw((v) => !v)}>
            {showPw ? t('auth.hide') : t('auth.show')}
          </button>
        </div>
        {alert}
        <div className="actions">
          <button className="act full" type="submit" aria-disabled={busy}>{t('auth.continue')}</button>
        </div>
        <p className="hint">{t('auth.help')}</p>
      </form>
    )
  }

  const codeBox = (
    <input id="si-code" ref={firstField} className="field code" inputMode="numeric" autoComplete="one-time-code"
      aria-label={t('auth.code_label')} maxLength={7} value={code} onChange={(e) => setCode(e.target.value)} />
  )
  const startAgain = (
    <button type="button" className="linkish" onClick={() => restart(null)}>{t('auth.start_again')}</button>
  )

  if (step.step === 'code') {
    return (
      <form className="box card" onSubmit={(e) => void submitCode(e)} noValidate>
        <h1>{t('auth.code_title')}</h1>
        <p className="what">{t('auth.code_what')}</p>
        <label htmlFor="si-code">{t('auth.code_label')}</label>
        {codeBox}
        {alert}
        <div className="actions">
          <button className="act" type="submit" aria-disabled={busy}>{t('auth.sign_in')}</button>
          {startAgain}
        </div>
        <p className="hint">{t('auth.code_hint')}</p>
      </form>
    )
  }

  return (
    <form className="box card wide" onSubmit={(e) => void submitCode(e)} noValidate>
      <h1>{t('auth.enrol_title')}</h1>
      <p className="what">{t('auth.enrol_what')}</p>
      <ol className="steps">
        <li>{t('auth.enrol_1')}</li>
        <li>
          {t('auth.enrol_2')}
          <br />
          <span className="key">{step.key}</span>
          <div className="kv">{t('auth.enrol_account', { account: step.account })}</div>
        </li>
        <li>
          {t('auth.enrol_3')}
          <br />
          {codeBox}
        </li>
      </ol>
      <p className="warn">{t('auth.enrol_warn')}</p>
      {alert}
      <div className="actions">
        <button className="act" type="submit" aria-disabled={busy}>{t('auth.enrol_confirm')}</button>
        {startAgain}
      </div>
    </form>
  )
}
