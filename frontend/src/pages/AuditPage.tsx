// F29 Admin part: the audit log, newest first, with filters, a chain check and a CSV export. Read only.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { auditCsvUrl, checkChain, readAudit, type AuditEvent, type ChainCheck, type Filter } from '../audit'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import { PageHead } from '../ui/Info'

/** The kinds of action an officer can choose, by the first word of the stored action. */
const KINDS = ['auth.', 'users.', 'batch.', 'complaint.', 'identifier.', 'capture.', 'score.', 'record.', 'review.', 'evidence.',
  'certificate.', 'notice.', 'monitor.', 'alert.', 'campaign.', 'intel.', 'rule_config.', 'network.', 'audit.', 'access.'] as const

const EMPTY: Filter = { action: '', entity_type: '', entity_id: '', actor: '' }

export default function AuditPage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const { t, i18n } = useTranslation()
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
    <div key={k}>
      <label htmlFor={`au-${k}`}>{t(`audit.f.${k}`)}</label>
      <input id={`au-${k}`} type="text" className="field" maxLength={100} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
    </div>
  )
  // An action or item THADAM has no words for (from a newer server) is shown as it is stored, never guessed.
  const say = (action: string) => (i18n.exists(`audit.a.${action}`) ? t(`audit.a.${action}`) : action)
  const item = (e: AuditEvent) => {
    const kind = t(`audit.item.${e.entity_type}`, { defaultValue: e.entity_type.replaceAll('_', ' ') })
    return <>{kind}{/^\d+$/.test(e.entity_id) ? ` ${e.entity_id}` : ''}</>
  }
  const facts = (e: AuditEvent): [string, string][] => [
    [t('audit.code'), e.action],
    [t('audit.f.entity_type'), e.entity_type],
    ...(e.entity_id ? [[t('audit.f.entity_id'), e.entity_id] as [string, string]] : []),
    ...Object.entries((e.payload ?? {}) as Record<string, unknown>).map(([k, v]): [string, string] =>
      [k.replaceAll('_', ' '), typeof v === 'string' ? v : JSON.stringify(v)]),
  ]

  return (
    <>
      <PageHead title={t('audit.title')} info={[t('audit.what')]}>
        <a className="file" href={auditCsvUrl(filter)} download>{t('audit.csv')}</a>
        <button type="button" className="act" onClick={() => void verify()}>{t('audit.verify')}</button>
      </PageHead>
      {chain && (chain.valid
        ? <p className="done" role="status">{t('audit.valid', { n: chain.checked })}</p>
        : <p className="err" role="alert">{t('audit.broken', { seq: chain.first_broken_seq ?? '?', problem: chain.problem ?? '' })}</p>)}
      {error && <p className="err" role="alert">{error}</p>}
      <form className="filters logf" onSubmit={(e) => { e.preventDefault(); apply() }}>
        <div>
          <label htmlFor="au-action">{t('audit.f.action')}</label>
          <select id="au-action" className="field" value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })}>
            <option value="">{t('audit.all')}</option>
            {KINDS.map((k) => <option key={k} value={k}>{t(`audit.kind.${k.slice(0, -1)}`)}</option>)}
          </select>
        </div>
        {(['actor', 'entity_type', 'entity_id'] as (keyof Filter)[]).map(field)}
        <button type="submit" className="plain">{t('audit.apply')}</button>
      </form>
      <Loading state={page}>
        <p className="small">{t('audit.count', { shown: rows.length, total: page.data?.total ?? 0 })}</p>
        <div className="box list">
          <table className="audit" aria-label={t('audit.table')}>
            <thead><tr>{(['at', 'who', 'action', 'entity', 'seq'] as const).map((c) => <th key={c} scope="col">{t(`audit.col.${c}`)}</th>)}</tr></thead>
            <tbody>{rows.map((e) => (
              <tr key={e.seq}>
                <td className="nw">{when(e.occurred_at)}</td>
                <td className="nw">{e.actor ?? t('audit.system')}</td>
                <td>
                  <details className="more">
                    <summary aria-label={t('audit.open_one', { what: say(e.action), n: e.seq })}>{say(e.action)}</summary>
                    <dl className="facts">{facts(e).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
                  </details>
                </td>
                <td>{item(e)}</td>
                <td className="num">{e.seq}</td>
              </tr>))}</tbody>
          </table>
        </div>
        {next ? <p><button type="button" className="plain" onClick={() => void loadOlder()}>{t('audit.older')}</button></p> : null}
      </Loading>
    </>
  )
}
