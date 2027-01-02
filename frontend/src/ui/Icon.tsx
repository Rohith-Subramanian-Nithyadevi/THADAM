// A small set of functional glyphs drawn for THADAM (C55; C48 g forbids decorative icons). Each one sits next to a
// word or carries an accessible name: an icon never stands alone as the only way to understand a control.
import type { SVGProps } from 'react'

const PATHS = {
  check: 'M4 10.5l3.5 3.5L16 5.5',
  cross: 'M5 5l10 10M15 5L5 15',
  warn: 'M10 3l8 14H2L10 3zm0 5v4m0 2.5v.5',
  info: 'M10 3a7 7 0 100 14 7 7 0 000-14zm0 6v5m0-8v.5',
  clock: 'M10 3a7 7 0 100 14 7 7 0 000-14zm0 3.5V10l2.5 2',
  copy: 'M7 7h9v9H7zM4 13V4h9',
  download: 'M10 3v10m-4-4l4 4 4-4M4 16h12',
  search: 'M8.5 3a5.5 5.5 0 104.1 9.2L17 16.5M8.5 3a5.5 5.5 0 010 11',
  sort: 'M6 4v12m-3-3l3 3 3-3M14 16V4m-3 3l3-3 3 3',
  up: 'M10 16V4m-5 5l5-5 5 5',
  down: 'M10 4v12m-5-5l5 5 5-5',
  chevron: 'M8 5l5 5-5 5',
  back: 'M12 5l-5 5 5 5',
  keyboard: 'M2 6h16v9H2zM5 9h1m3 0h1m3 0h1M6 12h8',
  plus: 'M10 4v12M4 10h12',
  sheet: 'M4 3h12v14H4zM4 7.5h12M4 12h12M9 7.5V17',
  stack: 'M10 3l7 3.5-7 3.5-7-3.5zM3 10l7 3.5 7-3.5M3 13.5L10 17l7-3.5',
  filter: 'M3 4h14l-5.5 6.5V16l-3-1.5v-4L3 4z',
} as const

export type IconName = keyof typeof PATHS

/** Decorative by default (hidden from screen readers); pass `label` when the icon itself must be announced. */
export function Icon({ name, label, size = 16, ...rest }: { name: IconName; label?: string; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 20 20" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={1.8}
      strokeLinecap="round" strokeLinejoin="round" focusable="false"
      {...(label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': true })} {...rest}>
      <path d={PATHS[name]} />
    </svg>
  )
}
