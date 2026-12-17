// F25: check a bundle file that came back from anywhere (a pen drive, an email), and see which file was changed.
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { verifyFile, type Checked } from '../cases'
import { useRefusal } from '../components/load'

export default function VerifyPage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<(Checked & { bundle_id: number | null; manifest_sha256: string | null }) | null>(null)

  const check = async () => {
    if (!file) return setError(t('verify.pick'))
    setBusy(true)
    setError(null)
    setResult(null)
    const r = await verifyFile(file)
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setResult(r.value)
  }

  return (
    <>
      <h1>{t('verify.title')}</h1>
      <p className="what">{t('verify.what')}</p>
      <p className="next">{t('verify.next')}</p>
      <p>
        <label htmlFor="vf-file">{t('verify.file')}</label>{' '}
        <input id="vf-file" type="file" accept=".zip,application/zip" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null) }} />{' '}
        <button type="button" className="act" aria-disabled={busy} onClick={() => void (busy ? undefined : check())}>{busy ? t('verify.checking') : t('verify.check')}</button>
      </p>
      {error && <p className="err" role="alert">{error}</p>}
      {result && (result.valid
        ? <p className="done" role="status">{t('verify.valid', { n: result.files_checked, id: result.bundle_id ?? '?' })}</p>
        : (
          <div className="err" role="alert">
            <p>{t('verify.invalid', { n: result.problems.length })}</p>
            <ul className="vals">{result.problems.map((p, i) => <li key={i}><span className="mono">{p.file}</span>: {p.problem}</li>)}</ul>
          </div>
        ))}
      {result?.manifest_sha256 && <p className="small mono wrap">manifest.json SHA-256 {result.manifest_sha256}</p>}
      <p className="small">{t('verify.not_stored')}</p>
    </>
  )
}
