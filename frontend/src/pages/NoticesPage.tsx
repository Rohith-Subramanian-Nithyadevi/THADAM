// F29: every draft notice in one list, with its state, the records it covers and its files. Notices are written and
// approved on the case view (F14); this list only reads and opens them.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { allNotices } from '../audit'
import { when } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'

const STATES = ['', 'preparing', 'awaiting_approval', 'approved', 'returned', 'failed'] as const

export default function NoticesPage({ onOpenCase, onSessionEnded }: { onOpenCase: (id: number) => void; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const [state, setState] = useState<(typeof STATES)[number]>('')
  const list = useLoad(useCallback(() => allNotices(), []), onSessionEnded)
  const rows = (list.data?.notices ?? []).filter((n) => !state || n.state === state)
  const ready = (s: string) => s === 'awaiting_approval' || s === 'approved' || s === 'returned'
  return (
    <>
      <h1>{t('notices.title')}</h1>
      <p className="what">{t('notices.what')}</p>
      <p>
        <label htmlFor="nt-state">{t('notices.filter')}</label>{' '}
        <select id="nt-state" value={state} onChange={(e) => setState(e.target.value as (typeof STATES)[number])}>
          {STATES.map((s) => <option key={s} value={s}>{s ? t(`case.o.state.${s}`) : t('notices.all')}</option>)}
        </select>
      </p>
      <Loading state={list}>
        {rows.length === 0 ? <p>{t('notices.none')}</p> : (
          <div className="box list">
            <table aria-label={t('notices.table')}>
              <thead><tr>{(['ref', 'state', 'by', 'records', 'files'] as const).map((c) => <th key={c} scope="col">{t(`notices.col.${c}`)}</th>)}</tr></thead>
              <tbody>{rows.map((n) => (
                <tr key={n.id}>
                  <td className="mono">{n.ref_no}</td>
                  <td>{t(`case.o.state.${n.state}`, { defaultValue: n.state })}</td>
                  <td>{n.created_by} · {when(n.created_at)}</td>
                  <td>{n.records.map((r) => (
                    <span key={r.record_id}>
                      <button type="button" className="linkish" onClick={() => onOpenCase(r.record_id)}>{t('notices.record', { id: r.record_id })}</button>
                      {!r.still_current && <> ({t('notices.newer')})</>}{' '}
                    </span>))}</td>
                  <td>{ready(n.state)
                    ? <><a href={`/api/v1/notices/${n.id}/docx`} download>DOCX</a> · <a href={`/api/v1/notices/${n.id}/pdf`} download>PDF</a></>
                    : '–'}</td>
                </tr>))}</tbody>
            </table>
          </div>
        )}
      </Loading>
    </>
  )
}
