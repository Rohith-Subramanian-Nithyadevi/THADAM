// The Links picture (Stage 2 design W8): this website in the centre, linked websites around it. Each edge is labelled
// in words; solid = strong, dashed = weak, and the edge label says which too (never line style alone). The table is
// the main, accessible view; this picture shows the same rows, so it is hidden from screen readers and summed up in
// one sentence instead. Own SVG, no library, no network.
import { useTranslation } from 'react-i18next'
import s from './LinkGraph.module.css'

export interface GraphLink { other: string; label: string; strong: boolean }

const W = 1000
const H = 480
const CX = W / 2
const CY = H / 2
const MAX = 16

export function LinkGraph({ centre, links }: { centre: string; links: GraphLink[] }) {
  const { t } = useTranslation()
  // One spoke per other website; several link types to the same site share the spoke and list their labels.
  // Strong reasons first, so a strong spoke is labelled with what makes it strong.
  const byOther = new Map<string, { labels: string[]; strong: boolean }>()
  for (const l of [...links].sort((a, b) => Number(b.strong) - Number(a.strong))) {
    const x = byOther.get(l.other) ?? { labels: [], strong: false }
    if (!x.labels.includes(l.label)) x.labels.push(l.label)
    x.strong = x.strong || l.strong
    byOther.set(l.other, x)
  }
  const spokes = [...byOther.entries()].sort((a, b) => Number(b[1].strong) - Number(a[1].strong) || a[0].localeCompare(b[0]))
  const shown = spokes.slice(0, MAX)
  const strong = spokes.filter(([, v]) => v.strong).length
  if (spokes.length === 0) return <p className="box body pad">{t('site.links.none')}</p>
  const at = (i: number) => {
    const a = (2 * Math.PI * i) / shown.length - Math.PI / 2
    return { x: CX + 220 * Math.cos(a), y: CY + 175 * Math.sin(a), c: Math.cos(a) }
  }
  return (
    <figure className={`box ${s.fig}`}>
      <svg viewBox={`0 0 ${W} ${H}`} className={s.svg} aria-hidden="true">
        {shown.map(([name, v], i) => {
          const p = at(i)
          return <line key={name} x1={CX} y1={CY} x2={p.x} y2={p.y} className={v.strong ? s.strong : s.weak} />
        })}
        {shown.map(([name, v], i) => {
          const p = at(i)
          const up = p.y < CY
          // One short reason under the name, said in words as well as by the line style. Side nodes carry their
          // label beside them, top and bottom nodes above or below, so neighbouring names do not run together.
          const first = v.labels[0].length > 30 ? `${v.labels[0].slice(0, 29).trimEnd()}…` : v.labels[0]  // full text in the table
          const word = `${first}${v.labels.length > 1 ? ` +${v.labels.length - 1}` : ''} (${t(v.strong ? 'site.links.strong' : 'site.links.weak')})`
          const side = Math.abs(p.c) > 0.35
          const anchor = side ? (p.c > 0 ? 'start' : 'end') : 'middle'
          const x = side ? p.x + (p.c > 0 ? 12 : -12) : p.x
          const y1 = side ? p.y - 3 : p.y + (up ? -27 : 22)
          return (
            <g key={`n-${name}`}>
              <circle cx={p.x} cy={p.y} r={7} className={s.node} />
              <text x={x} y={y1} textAnchor={anchor} className={s.name}>{name}</text>
              <text x={x} y={y1 + 15} textAnchor={anchor} className={s.edge}>{word}</text>
            </g>
          )
        })}
        <circle cx={CX} cy={CY} r={11} className={s.me} />
        <text x={CX} y={CY + 30} textAnchor="middle" className={s.meName}>{centre}</text>
      </svg>
      <figcaption className="small">
        {t('site.links.sum', { count: spokes.length, strong })}
        {spokes.length > MAX && <> {t('site.links.more', { count: spokes.length - MAX })}</>}
      </figcaption>
    </figure>
  )
}
