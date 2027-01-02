// The Filter button of the complaints table and its window: every filter and the order in one place (DECISIONS C73).
// The choices live in the address like the rest of the list; what is in use stays readable next to the button's row.
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { unwrap } from '../api/query'
import { Dialog } from '../ui/Dialog'
import { Icon } from '../ui/Icon'
import { getTypes, MONEY, RISKS, SORTS, type Narrow } from '../worklist'
import { day } from './FileTable'
import s from './Complaints.module.css'

const KEYS = ['high', 'risk', 'money', 'about', 'date_from', 'date_to', 'sort'] as const
type Key = (typeof KEYS)[number]
type Values = Record<Key, string | null>
const NONE: Values = { high: null, risk: null, money: null, about: null, date_from: null, date_to: null, sort: null }

const one = <T extends string>(all: readonly T[], x: string | null) => all.find((k) => k === x)
const date = (x: string | null) => (x && /^\d{4}-\d{2}-\d{2}$/.test(x) && !Number.isNaN(Date.parse(x)) && new Date(x).toISOString().startsWith(x) ? x : undefined)
/** What the address asks for. Anything it does not know is left out, so a changed address never breaks the page. */
export function narrowOf(search: URLSearchParams): Narrow {
  const high = search.get('high') === '1'
  const sort = one(SORTS, search.get('sort'))
  return {
    high, risk: high ? undefined : one(RISKS, search.get('risk')), money: one(MONEY, search.get('money')), about: search.get('about')?.slice(0, 300) || undefined,
    date_from: date(search.get('date_from')), date_to: date(search.get('date_to')), sort: sort === 'file' ? undefined : sort,
  }
}

export default function ComplaintFilter({ now, batch, onChange }: { now: Narrow; batch: string; onChange: (v: Partial<Values>) => void }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const used = inUse(now)
  return (
    <>
      <button type="button" className={s.capsule} aria-haspopup="dialog" data-on={used.length > 0 || undefined} onClick={() => setOpen(true)}>
        <Icon name="filter" size={15} />{used.length ? t('filter.button_n', { n: used.length }) : t('filter.button')}
      </button>
      {open && <Window now={now} batch={batch} onClose={() => setOpen(false)} onChange={(v) => { setOpen(false); onChange(v) }} />}
    </>
  )
}

const inUse = (f: Narrow): Key[] => KEYS.filter((k) => f[k])

/** The filters in use, in words. Pressing one takes it away. */
export function InUse({ now, onChange }: { now: Narrow; onChange: (v: Partial<Values>) => void }) {
  const { t } = useTranslation()
  const used = inUse(now)
  if (!used.length) return null
  const words: Record<Key, () => string> = {
    high: () => t('filter.risk.high_open'), risk: () => t(`filter.risk.${now.risk}`), money: () => `${t('list.col.lost')}: ${t(`filter.money.${now.money}`)}`, about: () => now.about!,
    date_from: () => t('filter.from_day', { day: day(now.date_from!) }), date_to: () => t('filter.to_day', { day: day(now.date_to!) }), sort: () => t(`filter.sort.${now.sort}`),
  }
  return (
    <div className={s.inuse} role="group" aria-label={t('filter.in_use')}>
      {used.map((k) => (
        <button key={k} type="button" aria-label={t('filter.remove', { what: words[k]() })} onClick={() => onChange({ [k]: null })}>{words[k]()}<Icon name="cross" size={12} /></button>
      ))}
      {used.length > 1 && <button type="button" className={s.clear} onClick={() => onChange(NONE)}>{t('filter.clear')}</button>}
    </div>
  )
}

function Window({ now, batch, onClose, onChange }: { now: Narrow; batch: string; onClose: () => void; onChange: (v: Values) => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({
    risk: now.high ? 'high_open' : now.risk ?? '', money: now.money ?? '', about: now.about ?? '', date_from: now.date_from ?? '', date_to: now.date_to ?? '', sort: now.sort ?? 'file' })
  const types = useQuery({ queryKey: ['complaint-types', batch], queryFn: () => unwrap(getTypes(batch)) })
  const names = types.data?.types.map((x) => x.name) ?? []
  const same = names.find((x) => x.toLowerCase() === v.about.trim().toLowerCase())
  const wrong = !!v.date_from && !!v.date_to && v.date_from > v.date_to
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (wrong) return
    const high = v.risk === 'high_open'
    onChange({ high: high ? '1' : null, risk: high ? null : v.risk || null, money: v.money || null, about: v.about || null,
      date_from: v.date_from || null, date_to: v.date_to || null, sort: v.sort === 'file' ? null : v.sort })
  }
  return (
    <Dialog title={t('filter.title')} onClose={onClose}>
      <form className={s.choices} onSubmit={submit}>
        <label>{t('filter.sort_by')}
          <select className="field" value={v.sort} onChange={set('sort')}>{SORTS.map((k) => <option key={k} value={k}>{t(`filter.sort.${k}`)}</option>)}</select>
        </label>
        <label>{t('filter.risk_of')}
          <select className="field" value={v.risk} onChange={set('risk')}>
            <option value="">{t('filter.any')}</option>
            {(['high_open', ...RISKS] as const).map((k) => <option key={k} value={k}>{t(`filter.risk.${k}`)}</option>)}
          </select>
        </label>
        <label>{t('list.col.lost')}
          <select className="field" value={v.money} onChange={set('money')}>
            <option value="">{t('filter.any')}</option>
            {MONEY.map((k) => <option key={k} value={k}>{t(`filter.money.${k}`)}</option>)}
          </select>
        </label>
        <label>{t('list.col.about')}
          <select className="field" value={same ?? v.about} onChange={set('about')} aria-describedby={types.isError ? 'cf-types' : undefined}>
            <option value="">{t('filter.any')}</option>
            {v.about && !same && <option value={v.about}>{v.about}</option>}
            {types.data?.types.map((x) => <option key={x.name} value={x.name}>{`${x.name} (${x.count.toLocaleString('en-IN')})`}</option>)}
          </select>
          {types.isError && <span id="cf-types" className="small">{t('filter.no_types')}</span>}
        </label>
        <fieldset>
          <legend>{t('filter.date')}</legend>
          <label>{t('filter.from')}<input type="date" className="field" value={v.date_from} onChange={set('date_from')} /></label>
          <label>{t('filter.to')}<input type="date" className="field" value={v.date_to} onChange={set('date_to')} aria-invalid={wrong || undefined} aria-describedby={wrong ? 'cf-dates' : undefined} /></label>
        </fieldset>
        {wrong && <p id="cf-dates" className="err" role="alert">{t('filter.dates_wrong')}</p>}
        <div className={s.end}>
          <button type="submit" className="act">{t('filter.apply')}</button>
          {inUse(now).length > 0 && <button type="button" className="plain" onClick={() => onChange(NONE)}>{t('filter.clear')}</button>}
        </div>
      </form>
    </Dialog>
  )
}
