// F29, Stage 6 (Stage 2 design S15): every draft notice in one list, with its state, the cases it covers and its files.
// Notices are written and approved on the case view (F14, notice steps); this list only reads and opens them.
// The state filter lives in the address bar. A draft is never sent from THADAM.
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { allNotices, type NoticeListRow } from '../audit'
import { setSearch, useLocation } from '../app/router'
import { when } from '../components/CaseBits'
import { Loading, useLoad } from '../components/load'
import { Badge, type Tone } from '../ui/Badge'
import { PageHead } from '../ui/Info'

const STATES = ['', 'awaiting_approval', 'preparing', 'approved', 'returned', 'failed'] as const
type State = (typeof STATES)[number]
const TONE: Record<string, Tone> = { approved: 'ok', awaiting_approval: 'wait', preparing: 'wait', returned: 'warn', failed: 'bad' }

export default function NoticesPage({ onOpenCase, onSessionEnded }: { onOpenCase: (id: number) => void; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const asked = (search.get('state') ?? '') as State
  const state: State = STATES.includes(asked) ? asked : ''
  const list = useLoad(useCallback(() => allNotices(), []), onSessionEnded)
  const all: NoticeListRow[] = list.data?.notices ?? []
  const rows = all.filter((n) => !state || n.state === state)
  const waiting = all.filter((n) => n.state === 'awaiting_approval').length
  const ready = (s: string) => s === 'awaiting_approval' || s === 'approved' || s === 'returned'
  return (
    <>
      <PageHead title={t('notices.title')} info={[t('notices.what'), t('notices.note')]} />
      {list.data && waiting > 0 && <p className="next">{t('notices.waiting', { count: waiting })}</p>}
      <div className="toolbar"><div>
        <label htmlFor="nt-state">{t('notices.filter')}</label>
        <select id="nt-state" className="field narrow" value={state}
          onChange={(e) => setSearch({ state: e.target.value || null }, { push: true })}>
          {STATES.map((s) => <option key={s} value={s}>{s ? t(`case.o.state.${s}`) : t('notices.all')}</option>)}
        </select>
      </div></div>
      <Loading state={list}>
        {rows.length === 0 ? <p className="box body pad">{t(state ? 'notices.none_state' : 'notices.none')}</p> : (
          <div className="box list">
            <table aria-label={t('notices.table')}>
              <thead><tr>{(['ref', 'state', 'by', 'records', 'files'] as const).map((c) => <th key={c} scope="col">{t(`notices.col.${c}`)}</th>)}</tr></thead>
              <tbody>{rows.map((n) => (
                <tr key={n.id}>
                  <td className="mono">{n.ref_no}<div className="small">{t('notices.template', { code: n.template })}</div></td>
                  <td><Badge tone={TONE[n.state] ?? 'unknown'} family="review">{t(`case.o.state.${n.state}`, { defaultValue: n.state })}</Badge></td>
                  <td>{n.created_by}<div className="small nw">{when(n.created_at)}</div></td>
                  <td>{n.records.map((r) => (
                    <span key={r.record_id}>
                      <button type="button" className="linkish" onClick={() => onOpenCase(r.record_id)}>{t('notices.record', { id: r.record_id })}</button>
                      {!r.still_current && <> ({t('notices.newer')})</>}{' '}
                    </span>))}</td>
                  <td>{ready(n.state)
                    ? <span className="rowacts"><a href={`/api/v1/notices/${n.id}/docx`} download>DOCX</a><a href={`/api/v1/notices/${n.id}/pdf`} download>PDF</a></span>
                    : '–'}</td>
                </tr>))}</tbody>
            </table>
          </div>
        )}
      </Loading>
    </>
  )
}
