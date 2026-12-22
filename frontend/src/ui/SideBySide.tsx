// Two names letter-aligned (Stage 2 design W6): a look-alike next to the name it resembles, with every letter that
// differs underlined and bold, so "1abbank" against "labbank" is seen at once. Not colour alone: underline + weight,
// and the screen reader hears how many letters differ. The likeness itself comes from F08; this only draws it.
import { useTranslation } from 'react-i18next'
import s from './SideBySide.module.css'

type Cell = { a: string; b: string; same: boolean }

/** Edit-distance alignment (insert, delete, change); a gap is shown as a middle dot. */
export function align(a: string, b: string): Cell[] {
  const A = Array.from(a)
  const B = Array.from(b)
  const d: number[][] = Array.from({ length: A.length + 1 }, (_, i) => Array.from({ length: B.length + 1 }, (_, j) => (i === 0 ? j : j === 0 ? i : 0)))
  for (let i = 1; i <= A.length; i++) {
    for (let j = 1; j <= B.length; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (A[i - 1] === B[j - 1] ? 0 : 1))
    }
  }
  const out: Cell[] = []
  let i = A.length
  let j = B.length
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && d[i][j] === d[i - 1][j - 1] + (A[i - 1] === B[j - 1] ? 0 : 1)) {
      out.push({ a: A[i - 1], b: B[j - 1], same: A[i - 1] === B[j - 1] })
      i--; j--
    } else if (i > 0 && d[i][j] === d[i - 1][j] + 1) {
      out.push({ a: A[i - 1], b: '·', same: false })
      i--
    } else {
      out.push({ a: '·', b: B[j - 1], same: false })
      j--
    }
  }
  return out.reverse()
}

export function SideBySide({ a, b }: { a: string; b: string }) {
  const { t } = useTranslation()
  if (!a || !b) return <>–</>
  const cells = align(a, b)
  const differ = cells.filter((c) => !c.same).length
  return (
    <span className={s.pair} role="img" aria-label={t('site.compare', { a, b, count: differ })}>
      {(['a', 'b'] as const).map((side) => (
        <span key={side} className={s.line} aria-hidden="true">
          {cells.map((c, k) => <span key={k} className={c.same ? s.same : s.diff}>{c[side]}</span>)}
        </span>
      ))}
    </span>
  )
}
