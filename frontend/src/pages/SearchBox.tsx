// The one-line top of a list page, and its small search box. The list follows the typing, a moment after the last letter.
import { useEffect, useState } from 'react'
import { Icon } from '../ui/Icon'
import s from './TopBar.module.css'

export const SEARCH_WAIT_MS = 250

export default function SearchBox({ value, label, onSearch }: { value: string; label: string; onSearch: (x: string | null) => void }) {
  const [typed, setTyped] = useState(value)
  // Back, or a filter taken away elsewhere, changes the address: the box then shows what the list is about.
  useEffect(() => setTyped((now) => (now.trim() === value ? now : value)), [value])
  useEffect(() => {
    if (typed.trim() === value) return
    const h = setTimeout(() => onSearch(typed.trim() || null), SEARCH_WAIT_MS)
    return () => clearTimeout(h)
  }, [typed]) // eslint-disable-line -- only typing searches, never a changed address
  return (
    <div className={s.search} role="search">
      <Icon name="search" size={16} />
      <input className="field" type="search" maxLength={200} value={typed} aria-label={label} placeholder={label} title={label} onChange={(e) => setTyped(e.target.value)} />
    </div>
  )
}
