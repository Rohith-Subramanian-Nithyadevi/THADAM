// F25: check a bundle file that came back from anywhere (a pen drive, an email), and see which file was changed.
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { verifyFile, type Checked } from '../cases'
import { Link } from '../app/router'
import { href } from '../app/routes'
import { useRefusal } from '../components/load'
import { PageHead } from '../ui/Info'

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
      <p className="back"><Link to={href('evidence')}>{t('evidence.title')}</Link></p>
      <PageHead title={t('verify.title')} info={[t('verify.what'), t('verify.next'), t('verify.not_stored')]} />
      <form className="box up" noValidate onSubmit={(e) => { e.preventDefault(); if (!busy) void check() }}>
        <div className="grow">
          <label htmlFor="vf-file">{t('verify.file')}</label>
          <input id="vf-file" type="file" accept=".zip,application/zip" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null) }} />
        </div>
        <button type="submit" className="act" aria-disabled={busy}>{busy ? t('verify.checking') : t('verify.check')}</button>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {result && (result.valid
        ? <p className="done" role="status">{t('verify.valid', { n: result.files_checked, id: result.bundle_id ?? '?' })}</p>
        : (
          <div className="err" role="alert">
            <p>{t('verify.invalid', { n: result.problems.length })}</p>
            <ul className="vals">{result.problems.map((p, i) => <li key={i}><span className="mono">{p.file}</span>: {p.problem}</li>)}</ul>
          </div>
        ))}
      {result?.manifest_sha256 && <p className="small wrap">manifest.json SHA-256 <code>{result.manifest_sha256}</code></p>}
    </>
  )
}
