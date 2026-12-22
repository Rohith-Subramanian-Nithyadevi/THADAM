// A plain, accessible data table (Stage 2 design §6.6). Sorting and paging are done by the server and live in the
// address bar, so this component only shows and reports: it never sorts or cuts rows itself.
// - Sortable headers are buttons inside <th aria-sort>.
// - Optional checkboxes select rows for actions that decide nothing (export, add to watch); decisions stay one by one.
// - On a phone the table scrolls sideways inside its card; the page itself never does.
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from './Button'
import { cx } from './cx'
import { Icon } from './Icon'
import s from './DataTable.module.css'

export interface Column<T> {
  key: string
  header: ReactNode
  cell: (row: T) => ReactNode
  sortable?: boolean
  align?: 'start' | 'end'
  /** Narrow screens may hide secondary columns; the first column (what the row is) is never hidden. */
  secondary?: boolean
  /** Share of the table, e.g. '28%', so columns keep their place from page to page. */
  width?: string
}

export type SortDir = 'asc' | 'desc'

export function DataTable<T>({ caption, columns, rows, rowKey, sort, onSort, selected, onSelect, empty, busy = false, quiet = false }: {
  caption: ReactNode
  /** The page title already says it: the caption is for screen readers only. */
  quiet?: boolean
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string
  sort?: { key: string; dir: SortDir }
  onSort?: (key: string, dir: SortDir) => void
  selected?: ReadonlySet<string>
  onSelect?: (next: Set<string>) => void
  empty?: ReactNode
  busy?: boolean
}) {
  const { t } = useTranslation()
  const keys = rows.map(rowKey)
  const allOn = selected !== undefined && keys.length > 0 && keys.every((k) => selected.has(k))
  const toggle = (k: string) => {
    if (!selected || !onSelect) return
    const next = new Set(selected)
    if (next.has(k)) next.delete(k)
    else next.add(k)
    onSelect(next)
  }
  const toggleAll = () => {
    if (!selected || !onSelect) return
    const next = new Set(selected)
    for (const k of keys) {
      if (allOn) next.delete(k)
      else next.add(k)
    }
    onSelect(next)
  }

  if (rows.length === 0 && empty !== undefined) return <>{empty}</>

  return (
    <div className={s.scroll} aria-busy={busy || undefined}>
      <table className={s.table}>
        <caption className={quiet ? 'sr-only' : s.caption}>{caption}</caption>
        <thead>
          <tr>
            {onSelect && (
              <th scope="col" className={s.check}>
                <input type="checkbox" checked={allOn} onChange={toggleAll} aria-label={t('ui.table.select_page')} />
              </th>
            )}
            {columns.map((c) => {
              const active = sort?.key === c.key
              const ariaSort = active ? (sort!.dir === 'asc' ? 'ascending' : 'descending') : c.sortable ? 'none' : undefined
              return (
                <th key={c.key} scope="col" style={c.width ? { width: c.width } : undefined} aria-sort={ariaSort} className={cx(c.align === 'end' && s.end, c.secondary && s.secondary)}>
                  {c.sortable && onSort ? (
                    <button type="button" className={s.sortBtn}
                      onClick={() => onSort(c.key, active && sort!.dir === 'desc' ? 'asc' : 'desc')}>
                      {c.header}
                      <Icon name={active ? (sort!.dir === 'asc' ? 'up' : 'down') : 'sort'} size={14} />
                    </button>
                  ) : c.header}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const k = rowKey(row)
            return (
              <tr key={k} className={selected?.has(k) ? s.selected : undefined}>
                {onSelect && (
                  <td className={s.check}>
                    <input type="checkbox" checked={selected?.has(k) ?? false} onChange={() => toggle(k)}
                      aria-label={t('ui.table.select_row', { row: k })} />
                  </td>
                )}
                {columns.map((c, i) => {
                  const cls = cx(c.align === 'end' && s.end, c.secondary && s.secondary)
                  return i === 0
                    ? <th key={c.key} scope="row" className={cx(s.rowHead, cls)}>{c.cell(row)}</th>
                    : <td key={c.key} className={cls}>{c.cell(row)}</td>
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** "1–50 of 312" with Previous / Next. `total` null = the server did not say; then Next depends on a full page. */
export function Pager({ offset, limit, shown, total, onPage }: {
  offset: number
  limit: number
  shown: number
  total: number | null
  onPage: (offset: number) => void
}) {
  const { t } = useTranslation()
  const first = shown === 0 ? 0 : offset + 1
  const last = offset + shown
  const more = total === null ? shown === limit : last < total
  return (
    <nav className={s.pager} aria-label={t('ui.table.pages')}>
      <span role="status">{total === null ? t('ui.table.range_open', { first, last }) : t('ui.table.range', { first, last, total })}</span>
      <span className={s.pagerBtns}>
        <Button size="sm" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - limit))}>
          <Icon name="back" size={14} /> {t('ui.table.previous')}
        </Button>
        <Button size="sm" disabled={!more} onClick={() => onPage(offset + limit)}>
          {t('ui.table.next')} <Icon name="chevron" size={14} />
        </Button>
      </span>
    </nav>
  )
}
