// F16: the blacklist sources (Admin only): load a list from a file, switch a list on or off.
import { useCallback, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { getListSources, loadList, switchSource, type ListSource } from '../cases'
import { when } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'
import { PageHead } from '../ui/Info'

export default function BlacklistsPage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const state = useLoad(useCallback(() => getListSources(), []), onSessionEnded)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [inputKey, setInputKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const sources = state.data?.sources ?? []
  const target = sources.find((s) => s.kind === 'file_list')

  const flip = async (s: ListSource) => {
    setError(null)
    setDone(null)
    const r = await switchSource(s.code, !s.enabled)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(t('blacklists.save_failed'))
    void state.reload()
  }
  const load = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || !target) return
    setDone(null)
    if (!file) return setError(t('blacklists.choose'))
    setError(null)
    setBusy(true)
    const r = await loadList(target.code, file)
    setBusy(false)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') {
      return setError(r.kind === 'error' && r.status === 422 ? t('blacklists.refused', { why: r.detail }) : t('blacklists.save_failed'))
    }
    setDone(t('blacklists.loaded', { n: r.value.entries.toLocaleString('en-US'), bad: r.value.bad_rows }))
    setFile(null)
    setInputKey((n) => n + 1)
    void state.reload()
  }
  const status = (s: ListSource) =>
    s.in_use ? (s.current ? ['st-ok', 'on'] : ['lv-medium', 'old']) : s.enabled && s.lab_only ? ['st-unknown', 'lab_off'] : ['st-unknown', 'off']

  return (
    <>
      <PageHead title={t('blacklists.title')} info={[t('blacklists.what'), t('blacklists.next'), t('blacklists.local')]} />
      {error && <p className="err" role="alert">{error}</p>}
      {done && <p className="done" role="status">{done}</p>}
      <Loading state={state}>
        <div className="box list">
          <table>
            <thead><tr>
              <th scope="col">{t('blacklists.col.name')}</th><th scope="col" className="num">{t('blacklists.col.entries')}</th>
              <th scope="col">{t('blacklists.col.copy')}</th><th scope="col">{t('blacklists.col.state')}</th>
              <th scope="col"><span className="sr-only">{t('blacklists.col.actions')}</span></th></tr></thead>
            <tbody>{sources.map((s) => {
              const [cls, word] = status(s)
              return (
                <tr key={s.code}>
                  <td><b>{s.name}</b><div className="small">{s.licence_note}</div></td>
                  <td className="num">{s.entries.toLocaleString('en-US')}</td>
                  <td>{s.refreshed_at ? when(s.refreshed_at) : t(s.entries > 0 ? 'blacklists.idle' : 'blacklists.never')}
                    <div className="small">{t('blacklists.keeps', { n: s.ttl_hours })}</div>
                    {s.last_status && s.last_status !== 'ok' && <div className="warn2">{t('blacklists.failed', { why: s.last_detail ?? s.last_status })}</div>}</td>
                  <td><span className={`badge ${cls}`}>{t(`blacklists.${word}`)}</span></td>
                  <td className="acts">{s.authorised && (
                    <button type="button" className="mini" aria-label={t(s.enabled ? 'blacklists.switch_off_one' : 'blacklists.switch_on_one', { name: s.name })}
                      onClick={() => void flip(s)}>{t(s.enabled ? 'blacklists.switch_off' : 'blacklists.switch_on')}</button>)}</td>
                </tr>
              )
            })}</tbody>
          </table>
        </div>
        {target && (
          <>
            <h2 className="part">{t('blacklists.load_title')}</h2>
            <form className="box up" onSubmit={(e) => void load(e)} noValidate>
              <div className="grow">
                <label htmlFor="bl-file">{t('blacklists.file', { name: target.name })}</label>
                <input key={inputKey} id="bl-file" type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              </div>
              <button className="act" type="submit" aria-disabled={busy}>{t('blacklists.load')}</button>
            </form>
            <p className="small">{t('blacklists.load_hint')}</p>
          </>
        )}
      </Loading>
    </>
  )
}
