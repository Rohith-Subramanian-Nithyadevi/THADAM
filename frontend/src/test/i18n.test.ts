import { describe, expect, it } from 'vitest'
import en from '../locales/en.json'
import ta from '../locales/ta.json'

function flatten(obj: unknown, prefix = ''): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(obj as Record<string, unknown>)) {
    const key = prefix ? `${prefix}.${k}` : k
    if (v && typeof v === 'object') Object.assign(out, flatten(v, key))
    else out[key] = v
  }
  return out
}

describe('translations', () => {
  const e = flatten(en)
  const t = flatten(ta)

  it('English and Tamil have exactly the same keys', () => {
    expect(Object.keys(t).sort()).toEqual(Object.keys(e).sort())
  })

  it('no string is empty', () => {
    for (const [k, v] of Object.entries({ ...e, ...t })) expect(String(v).trim(), k).not.toBe('')
  })

  it('Tamil strings are really Tamil (except names kept in English)', () => {
    // 'AI' is the short mark the Tamil screens already use inside sentences; range_open is numbers only.
    const keepEnglish = new Set(['app.name', 'lang.en', '_meta.status', 'ui.ai.chip', 'ui.ai.prefix', 'ui.table.range_open'])
    for (const [k, v] of Object.entries(t)) {
      if (keepEnglish.has(k)) continue
      expect(String(v), k).toMatch(/[஀-௿]/)
    }
  })

  it('placeholders match between languages', () => {
    const vars = (s: unknown) => (String(s).match(/{{\w+}}/g) ?? []).sort()
    for (const k of Object.keys(e)) expect(vars(t[k]), k).toEqual(vars(e[k]))
  })
})
