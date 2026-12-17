// F29 Admin part: the audit log, newest first, with filters, a chain check and a CSV export. Read only.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { auditCsvUrl, checkChain, readAudit, type AuditEvent, type ChainCheck, type Filter } from '../audit'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'

const EMPTY: Filter = { action: '', entity_type: '', entity_id: '', actor: '' }

export default function AuditPage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const [draft, setDraft] = useState<Filter>(EMPTY)
  const [filter, setFilter] = useState<Filter>(EMPTY)
  const [more, setMore] = useState<AuditEvent[]>([])
  const [older, setOlder] = useState<number | null | undefined>(undefined)
  const [chain, setChain] = useState<ChainCheck | null>(null)
  const [error, setError] = useState<string | null>(null)
  const page = useLoad(useCallback(() => readAudit(filter), [filter]), onSessionEnded)
  const next = older === undefined ? page.data?.older ?? null : older
  const rows = [...(page.data?.events ?? []), ...more]

  const apply = () => { setMore([]); setOlder(undefined); setFilter({ ...draft }) }
  const loadOlder = async () => {
    if (!next) return
    const r = await readAudit(filter, next)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setMore((m) => [...m, ...r.value.events])
    setOlder(r.value.older)
  }
  const verify = async () => {
    setError(null)
    const r = await checkChain()
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setChain(r.value)
  }
  const field = (k: keyof Filter) => (
    <label key={k}>{t(`audit.f.${k}`)}{' '}
      <input type="text" size={16} maxLength={100} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
    </label>
  )

  return (
    <>
      <h1>{t('audit.title')}</h1>
      <p className="what">{t('audit.what')}</p>
      <p className="rowacts">
        <button type="button" className="plain" onClick={() => void verify()}>{t('audit.verify')}</button>{' '}
        <a href={auditCsvUrl(filter)} download>{t('audit.csv')}</a>
      </p>
      {chain && (chain.valid
        ? <p className="done" role="status">{t('audit.valid', { n: chain.checked })}</p>
        : <p className="err" role="alert">{t('audit.broken', { seq: chain.first_broken_seq ?? '?', problem: chain.problem ?? '' })}</p>)}
      {error && <p className="err" role="alert">{error}</p>}
      <form className="rowacts" onSubmit={(e) => { e.preventDefault(); apply() }}>
        {(['action', 'entity_type', 'entity_id', 'actor'] as (keyof Filter)[]).map(field)}
        <button type="submit" className="plain">{t('audit.apply')}</button>
      </form>
      <Loading state={page}>
        <p className="small">{t('audit.count', { shown: rows.length, total: page.data?.total ?? 0 })}</p>
        <div className="box list">
          <table className="audit" aria-label={t('audit.table')}>
            <thead><tr>{(['seq', 'at', 'who', 'action', 'entity', 'details'] as const).map((c) => <th key={c} scope="col">{t(`audit.col.${c}`)}</th>)}</tr></thead>
            <tbody>{rows.map((e) => (
              <tr key={e.seq}>
                <td>{e.seq}</td><td className="nowrap">{when(e.occurred_at)}</td>
                <td>{e.actor ?? t('audit.system')}</td>
                <td className="mono">{e.action}</td>
                <td className="mono wrap">{e.entity_type} {e.entity_id}</td>
                <td className="small mono wrap">{JSON.stringify(e.payload).slice(0, 300)}</td>
              </tr>))}</tbody>
          </table>
        </div>
        {next ? <p><button type="button" className="plain" onClick={() => void loadOlder()}>{t('audit.older')}</button></p> : null}
      </Loading>
    </>
  )
}
