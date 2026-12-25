// F27 / F29 Admin: rule configurations. Admin writes a draft (weights 1-10, level thresholds); anyone who may read sees
// the back-test (rank and level of every stored case under the active rules and under the draft); a Reviewer who did
// not write it activates it. A draft that makes an action of Action Recommended impossible is refused with the reason.
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me } from '../api'
import { activate, backTest, listConfigs, readConfig, saveDraft, type BackTest, type Config, type ConfigRow } from '../rules'
import { when } from '../components/CaseBits'
import { Loading, useLoad, useRefusal } from '../components/load'
import { Badge, type Tone } from '../ui/Badge'
import { PageHead, WithInfo } from '../ui/Info'

const TONE: Record<string, Tone> = { active: 'ok', draft: 'wait' }

export default function RulesPage({ me, onSessionEnded }: { me: Me; onSessionEnded: () => void }) {
  const { t, i18n } = useTranslation()
  const refusal = useRefusal()
  const list = useLoad(useCallback(() => listConfigs(), []), onSessionEnded)
  const [open, setOpen] = useState<(ConfigRow & { config: Config }) | null>(null)
  const [edit, setEdit] = useState<Config | null>(null)
  const [note, setNote] = useState('')
  const [test, setTest] = useState<BackTest | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const [done, setDone] = useState<string | null>(null)

  const reset = () => { setError(null); setProblems([]); setDone(null) }
  const show = async (id: number, keep = false) => {
    if (!keep) reset()
    setTest(null); setEdit(null)
    const r = await readConfig(id)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setOpen(r.value)
  }
  const runTest = async (id: number) => {
    reset()
    const r = await backTest(id)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setTest(r.value)
  }
  const save = async () => {
    if (!edit) return
    reset()
    const r = await saveDraft(edit, note)
    if (r.kind === 'invalid') return setProblems(r.errors)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setDone(t('rules.saved', { v: r.value.version }))
    setEdit(null)
    void list.reload()
    void show(r.value.id, true)
  }
  const turnOn = async (id: number) => {
    reset()
    const r = await activate(id)
    if (r.kind === 'unreachable_action') return setProblems(r.reasons)
    if (r.kind === 'signed_out') return onSessionEnded()
    if (r.kind !== 'ok') return setError(refusal(r))
    setDone(t('rules.activated', { n: r.value.rescore_queued }))
    void list.reload()
    void show(id, true)
  }
  const title = (en: string, ta: string) => (i18n.language === 'ta' ? ta : en)
  const cfg = edit ?? open?.config
  const place = (x: { rank: number; level: string | null; pct: string | number | null }) => (
    <><b>{x.level ? t(`rules.level.${x.level}`, { defaultValue: x.level }) : t('rules.no_level')}</b>
      <div className="small">{t('rules.place', { rank: x.rank, pct: x.pct ?? '-' })}</div></>
  )

  return (
    <>
      <PageHead title={t('rules.title')} info={[t('rules.what'), t('rules.placeholder')]} tag="PLACEHOLDER - NOT THE OFFICIAL SCHEMA" />
      {error && <p className="err" role="alert">{error}</p>}
      {problems.length > 0 && <div className="err" role="alert"><p>{t('rules.refused')}</p><ul className="vals">{problems.map((p, i) => <li key={i}>{p}</li>)}</ul></div>}
      {done && <p className="done" role="status">{done}</p>}
      <Loading state={list}>
        <div className="box list">
          <table aria-label={t('rules.list')}>
            <thead><tr><th scope="col">{t('rules.col.version')}</th><th scope="col">{t('rules.col.state')}</th><th scope="col">{t('rules.col.note')}</th>
              <th scope="col">{t('rules.col.by')}</th><th scope="col"><span className="sr-only">{t('rules.col.open')}</span></th></tr></thead>
            <tbody>{list.data?.configs.map((c) => (
              <tr key={c.id}>
                <td><b>{c.version}</b></td><td><Badge tone={TONE[c.state] ?? 'unknown'}>{t(`rules.state.${c.state}`)}</Badge></td><td>{c.note}</td>
                <td>{c.authored_by ?? t('rules.shipped')}{c.activated_by ? <div className="small">{t('rules.activated_by', { who: c.activated_by, at: when(c.activated_at ?? '') })}</div> : null}</td>
                <td className="acts"><button type="button" className="mini" aria-pressed={open?.id === c.id} aria-label={t('rules.open_v', { v: c.version })} onClick={() => void show(c.id)}>{t('rules.col.open')}</button></td>
              </tr>))}</tbody>
          </table>
        </div>
      </Loading>
      {open && cfg && (
        <section aria-labelledby="rc-h">
          <div className="partline rc">
          <h2 className="part" id="rc-h">{edit ? t('rules.new_draft', { v: open.version }) : t('rules.version', { v: open.version, state: t(`rules.state.${open.state}`) })}</h2>
          <div className="tools">
            {me.role === 'admin' && !edit && <button type="button" className="plain" onClick={() => { reset(); setEdit(structuredClone(open.config)); setNote('') }}>{t('rules.copy')}</button>}
            {open.state === 'draft' && !edit && <button type="button" className="plain" onClick={() => void runTest(open.id)}>{t('rules.back_test')}</button>}
            {open.state === 'draft' && !edit && me.role === 'reviewer' && <button type="button" className="act" onClick={() => void turnOn(open.id)}>{t('rules.activate')}</button>}
          </div>
          </div>
        {test && (
          <section aria-labelledby="bt-h">
            <WithInfo about={t('rules.title')} info={t('rules.bt_note')}><h2 className="part" id="bt-h">{t('rules.bt_title', { d: test.draft.version, a: test.active.version })}</h2></WithInfo>
            <p>{t('rules.bt_sum', { n: test.websites, up: test.moved_up, down: test.moved_down, lv: test.level_changed })}</p>
            {test.unreachable.length > 0 && <div className="err" role="alert"><p>{t('rules.bt_unreachable')}</p><ul className="vals">{test.unreachable.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
            <div className="box list">
              <table aria-label={t('rules.bt_table')}>
                <thead><tr><th scope="col">{t('rules.col.website')}</th><th scope="col">{t('rules.col.now')}</th><th scope="col">{t('rules.col.draft')}</th><th scope="col">{t('rules.col.move')}</th></tr></thead>
                <tbody>{[...test.sites].sort((a, b) => Number(b.level_changed) - Number(a.level_changed) || Math.abs(b.rank_change) - Math.abs(a.rank_change) || a.now.rank - b.now.rank).map((s) => (
                  <tr key={s.website_id}>
                    <td className="wrap">{s.website}</td>
                    <td>{place(s.now)}</td>
                    <td>{place(s.draft)}</td>
                    <td>{s.rank_change > 0 ? t('rules.up', { n: s.rank_change }) : s.rank_change < 0 ? t('rules.down', { n: -s.rank_change }) : t('rules.same')}{s.level_changed ? <div><b>{t('rules.level_changed')}</b></div> : null}</td>
                  </tr>))}</tbody>
              </table>
            </div>
          </section>
        )}
          {edit && (
            <form className="box body rcwhy" onSubmit={(e) => { e.preventDefault(); void save() }}>
              <label htmlFor="rc-note">{t('rules.note')}</label>
              <textarea id="rc-note" className="field" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="rowacts">
                <button type="submit" className="act">{t('rules.save')}</button>
                <button type="button" className="plain" onClick={() => { setEdit(null); reset() }}>{t('rules.cancel')}</button>
              </div>
            </form>
          )}
          <h3>{t('rules.levels')}</h3>
          <div className="box levels">{cfg.levels.map((lv, i) => (
            <div key={lv.level}>
              <span className={`badge lv-${lv.level}`}>{t(`rules.level.${lv.level}`, { defaultValue: lv.level })}</span>
              {edit && i > 0
                ? <span>{t('rules.starts')} <input type="text" className="field" inputMode="decimal" size={5} value={String(lv.min_pct)} aria-label={t('rules.min_of', { level: t(`rules.level.${lv.level}`, { defaultValue: lv.level }) })}
                    onChange={(e) => { const c = structuredClone(edit); c.levels[i].min_pct = /^\d+$/.test(e.target.value) ? Number(e.target.value) : e.target.value; setEdit(c) }} /> %</span>
                : <span>{t('rules.starts')} {String(lv.min_pct)} %</span>}
            </div>))}</div>
          <h3>{t('rules.rules')}</h3>
          <div className="box list">
            <table aria-label={t('rules.rules')}>
              <thead><tr><th scope="col">{t('rules.col.rule')}</th><th scope="col" className="num">{t('rules.col.weight')}</th><th scope="col">{t('rules.col.built')}</th></tr></thead>
              <tbody>{cfg.rules.map((r, i) => (
                <tr key={r.code}>
                  <td><span className="small code">{r.code}</span> {title(r.title_en, r.title_ta)}</td>
                  <td className="num">{edit
                    ? <input type="number" className="field weight" min={1} max={10} value={r.weight} aria-label={t('rules.weight_of', { code: r.code })}
                        onChange={(e) => { const c = structuredClone(edit); c.rules[i].weight = Number(e.target.value); setEdit(c) }} />
                    : r.weight}</td>
                  <td>{r.detector === 'not_built' ? <Badge tone="unknown">{t('rules.not_built')}</Badge> : t('rules.built')}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </section>
      )}
    </>
  )
}
