// F29, Stage 6 (Stage 2 design S15): every draft notice in one list, with its state, the cases it covers and its files.
// Notices are written and approved on the case view (F14, notice steps); this list only reads and opens them.
// The state filter lives in the address bar. A draft is never sent from THADAM.
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { allNotices, type NoticeListRow } from '../audit'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { when } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'
import { Badge, type Tone } from '../ui/Badge'
import { PageHead } from '../ui/Info'
import { EmptyState } from '../ui/States'

const STATES = ['', 'awaiting_approval', 'preparing', 'approved', 'returned', 'failed'] as const
type State = (typeof STATES)[number]
const TONE: Record<string, Tone> = { approved: 'ok', awaiting_approval: 'wait', preparing: 'wait', returned: 'warn', failed: 'bad' }

export default function NoticesPage({ onSessionEnded }: { onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const asked = (search.get('state') ?? '') as State
  const state: State = STATES.includes(asked) ? asked : ''
  const list = useLoad(useCallback(() => allNotices(), []), onSessionEnded)
  const all: NoticeListRow[] = list.data?.notices ?? []
  const rows = all.filter((n) => !state || n.state === state)
  // Only the states that hold a notice are offered, with their number; the one asked for stays even when empty.
  const count = (x: State) => (x ? all.filter((n) => n.state === x).length : all.length)
  const offered = STATES.filter((x) => !x || x === state || count(x) > 0)
  const ready = (s: string) => s === 'awaiting_approval' || s === 'approved' || s === 'returned'
  return (
    <>
      <PageHead title={t('notices.title')} info={[t('notices.what'), t('notices.note')]} />
      {all.length > 0 && (
        <div className="tabs sub" role="group" aria-label={t('notices.filter')}>
          {offered.map((x) => (
            <button key={x} type="button" className="mini" aria-pressed={x === state} onClick={() => setSearch({ state: x || null }, { push: true })}>
              {x ? t(`case.o.state.${x}`) : t('notices.all')} ({count(x)})</button>
          ))}
        </div>
      )}
      <Loading state={list}>
        {rows.length === 0 ? (state ? <p className="box body pad">{t('notices.none_state')}</p> : <EmptyState title={t('notices.none')} />) : (
          <div className="box list">
            <table aria-label={t('notices.table')} className="notes">
              <thead><tr>{(['ref', 'records', 'state', 'by', 'files'] as const).map((c) => <th key={c} scope="col">{t(`notices.col.${c}`)}</th>)}</tr></thead>
              <tbody>{rows.map((n) => (
                <tr key={n.id}>
                  <td><b>{n.ref_no}</b></td>
                  <td><ul className="plainlist">{n.records.map((r) => (
                    <li key={r.record_id}>
                      <Link to={`${href('case', { id: r.record_id })}?tab=evidence`}>{r.website ?? t('notices.record', { id: r.record_id })}</Link>
                      {r.ack_no && <div className="small">{r.ack_no}</div>}
                      {!r.still_current && <div className="warn2">{t('notices.newer')}</div>}
                    </li>))}</ul></td>
                  <td><Badge tone={TONE[n.state] ?? 'unknown'} family="review">{t(`case.o.state.${n.state}`, { defaultValue: n.state })}</Badge></td>
                  <td>{n.created_by}<div className="small nw">{when(n.created_at)}</div></td>
                  <td>{ready(n.state)
                    ? <span className="rowacts"><a className="file" href={`/api/v1/notices/${n.id}/docx`} download aria-label={t('notices.word_one', { ref: n.ref_no })}>Word</a><a className="file" href={`/api/v1/notices/${n.id}/pdf`} download aria-label={t('notices.pdf_one', { ref: n.ref_no })}>PDF</a></span>
                    : <span className="small">{t('notices.no_files')}</span>}</td>
                </tr>))}</tbody>
            </table>
          </div>
        )}
      </Loading>
    </>
  )
}
