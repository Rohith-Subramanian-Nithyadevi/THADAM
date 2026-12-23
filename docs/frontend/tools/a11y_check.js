// THADAM Stage 8 accessibility check, run inside the browser on one screen (paste into the console, or through the
// browser tool). It does not change the page. Call a11y() for this screen, or await sweep([addresses]) to walk
// several screens of the signed-in role and get only the problems. a11y() returns one JSON object:
//   contrast: every visible text element whose colour/background ratio is under WCAG 2.x AA
//             (4.5:1 normal text, 3:1 large text = 24 px, or 18.66 px bold); lowest ratio seen
//   unnamed:  buttons, links, inputs, selects, textareas with no accessible name
//   ids:      duplicate id values
//   headings: page has exactly one h1? any skipped levels (h2 -> h4)?
//   images:   img without alt
//   targets:  clickable controls smaller than 44 x 44 px when the screen is 600 px or narrower (C48 e)
//   cut:      (sweep only) text wider than its box (23 Dec; a heading kept for screen readers is a false alarm)
//   english:  (sweep only) English left on a Tamil screen (23 Dec; PS names and values from files stay English on purpose)
//   overflow: page wider than the window (sideways scroll)
// Limits: the background is found by walking up to the first ancestor with a solid background colour; text over
// images or semi-transparent layers is listed under "skipped", not judged. Only what is on screen now is checked.
window.a11y = () => {
// THADAM Stage 8 accessibility check, run inside the browser on one screen (paste into the console, or through the
// browser tool). It does not change the page. It returns one JSON object:
//   contrast: every visible text element whose colour/background ratio is under WCAG 2.x AA
//             (4.5:1 normal text, 3:1 large text = 24 px, or 18.66 px bold); lowest ratio seen
//   unnamed:  buttons, links, inputs, selects, textareas with no accessible name
//   ids:      duplicate id values
//   headings: page has exactly one h1? any skipped levels (h2 -> h4)?
//   images:   img without alt
//   targets:  clickable controls smaller than 44 x 44 px when the screen is 600 px or narrower (C48 e)
//   overflow: page wider than the window (sideways scroll)
// Limits: the background is found by walking up to the first ancestor with a solid background colour; text over
// images or semi-transparent layers is listed under "skipped", not judged. Only what is on screen now is checked.
return (() => {
  const parse = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/)
    if (!m) return null
    const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number)
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }
  }
  const lum = ({ r, g, b }) => {
    const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
  }
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
  const visible = (el) => {
    const r = el.getBoundingClientRect()
    const s = getComputedStyle(el)
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.1
  }
  const srOnly = (el) => { const r = el.getBoundingClientRect(); return r.width <= 1 && r.height <= 1 }
  const background = (el) => {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n)
      if (s.backgroundImage && s.backgroundImage !== 'none' && !s.backgroundImage.startsWith('linear-gradient')) return null
      const c = parse(s.backgroundColor)
      if (c && c.a === 1) return c
      if (c && c.a > 0 && c.a < 1) return null
    }
    return { r: 255, g: 255, b: 255, a: 1 }
  }
  const label = (el) => (el.id ? `#${el.id}` : el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : ''))
  const text = (el) => (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 50)

  const contrast = []; const skipped = []; let lowest = 99
  const all = [...document.querySelectorAll('body *')]
  for (const el of all) {
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())
    if (!own || !visible(el) || srOnly(el) || el.closest('[aria-hidden="true"]')) continue
    const s = getComputedStyle(el)
    const fg = parse(s.color); const bg = background(el)
    if (!fg || !bg) { skipped.push(`${label(el)} "${text(el)}"`); continue }
    const r = ratio(fg, bg)
    const size = parseFloat(s.fontSize); const bold = Number(s.fontWeight) >= 700
    const large = size >= 24 || (bold && size >= 18.66)
    const need = large ? 3 : 4.5
    lowest = Math.min(lowest, r)
    if (r < need) contrast.push(`${r.toFixed(2)}:1 (need ${need}) ${label(el)} "${text(el)}" ${s.color} on rgb(${bg.r},${bg.g},${bg.b})`)
  }

  const name = (el) => {
    if (el.getAttribute('aria-label')?.trim()) return true
    const by = el.getAttribute('aria-labelledby')
    if (by && by.split(' ').some((id) => document.getElementById(id)?.textContent.trim())) return true
    if (el.title?.trim()) return true
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName)) {
      if (el.type === 'hidden') return true
      if (el.labels && [...el.labels].some((l) => l.textContent.trim())) return true
      if (el.type === 'submit' || el.type === 'button') return !!el.value
      return false
    }
    return !!(el.textContent.trim() || el.querySelector('img[alt]:not([alt=""])'))
  }
  const controls = [...document.querySelectorAll('button, a[href], input, select, textarea, [role="button"], [role="tab"], [role="link"]')]
  const unnamed = controls.filter((el) => visible(el) && !name(el)).map((el) => `${label(el)} ${el.outerHTML.slice(0, 90)}`)

  const seen = {}; for (const el of document.querySelectorAll('[id]')) seen[el.id] = (seen[el.id] || 0) + 1
  const ids = Object.entries(seen).filter(([, n]) => n > 1).map(([id, n]) => `${id} x${n}`)

  const hs = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(visible)
  const levels = hs.map((h) => Number(h.tagName[1]))
  const skips = []; for (let i = 1; i < levels.length; i += 1) if (levels[i] > levels[i - 1] + 1) skips.push(`h${levels[i - 1]} -> h${levels[i]} "${text(hs[i])}"`)
  const headings = { h1: levels.filter((l) => l === 1).length, skips }

  const images = [...document.querySelectorAll('img:not([alt])')].map(label)

  const targets = []
  if (document.documentElement.clientWidth <= 600) {
    for (const el of controls) {
      if (!visible(el) || srOnly(el) || el.type === 'radio' || el.type === 'checkbox' || el.type === 'hidden') continue
      const r = el.getBoundingClientRect()
      if (r.width < 44 || r.height < 44) {
        // A link inside running text is exempt (WCAG 2.5.8 inline exception).
        const inline = el.tagName === 'A' && getComputedStyle(el).display === 'inline'
        if (!inline) targets.push(`${Math.round(r.width)}x${Math.round(r.height)} ${label(el)} "${text(el)}"`)
      }
    }
  }
  // clientWidth, not innerWidth: a phone browser widens its layout viewport (innerWidth) to fit content that is too
  // wide, so innerWidth would hide the very overflow this looks for.
  const overflow = document.documentElement.scrollWidth > document.documentElement.clientWidth + 1
  return {
    path: location.pathname + location.search, width: document.documentElement.clientWidth, lang: document.documentElement.lang,
    lowest: Number(lowest.toFixed(2)), contrast, unnamed, ids, headings, images, targets, overflow,
    skipped: skipped.length,
  }
})()
}
window.sweep = async (paths) => {
  const out = {}
  const go = (p) => { history.pushState(null, '', p); dispatchEvent(new PopStateEvent('popstate')) }
  const busy = () => /Loading|ஏற்றப்படுகிறது|Counting|எண்ணப்/.test(document.querySelector('main')?.innerText ?? '') || document.querySelector('[aria-busy="true"]')
  for (const p of paths) {
    go(p); await new Promise((r) => setTimeout(r, 350))
    for (let i = 0; i < 40 && busy(); i += 1) await new Promise((r) => setTimeout(r, 150))
    await new Promise((r) => setTimeout(r, 200))
    const a = window.a11y(); const bad = []
    for (const k of ['contrast', 'unnamed', 'ids', 'images', 'targets']) if (a[k].length) bad.push([k, [...new Set(a[k])].slice(0, 6)])
    if (a.headings.h1 !== 1 || a.headings.skips.length) bad.push(['headings', a.headings])
    if (a.overflow) { const w = document.documentElement.clientWidth; bad.push(['overflow', [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().right > w + 1 && !e.closest('[style*=overflow]')).slice(0, 4).map((e) => e.tagName + '.' + e.className + ' ' + e.textContent.slice(0, 40))]) }
    // text cut off inside its own box
    const cut = [...document.querySelectorAll('main button, main th, main td, main h1, main h2, main label, .side a, .badge')].filter((e) => e.scrollWidth > e.clientWidth + 2 && e.clientWidth > 0 && getComputedStyle(e).display !== 'inline' && e.textContent.trim() !== 'i')
    if (cut.length) bad.push(['cut', [...new Set(cut.map((e) => e.tagName + ' ' + e.textContent.trim().slice(0, 50)))].slice(0, 5)])
    if (document.documentElement.lang === 'ta') {
      const en = new Set(); const w = document.createTreeWalker(document.body, 4)
      while (w.nextNode()) { const t = w.currentNode.textContent.trim(); const e = w.currentNode.parentElement
        if (t.length > 3 && !/^SYNTHETIC|Scam|Fraud|Related|Romance|Police|police|Sir not/.test(t) && !/[\u0B80-\u0BFF]/.test(t) && /[a-z]{3,} [a-z]{2,}/i.test(t) && !e.closest('script,style,.mono,[lang=en]') && e.getClientRects().length) en.add(t.slice(0, 70)) }
      if (en.size) bad.push(['english', [...en].slice(0, 30)])
    }
    if (/\b[a-z]+(\.[a-z_]+){1,4}\b/.test('') ) {}
    const keys = (document.body.innerText.match(/\b(?:nav|case|steps|list|today|ui|reports|site|ids|ci|mon|wl|appr|queue|dash)\.[a-z_]+(?:\.[a-z_]+)*\b/g) || []); if (keys.length) bad.push(['raw keys', keys.slice(0, 5)])
    if (location.pathname !== p.split('?')[0]) bad.push(['went to', location.pathname])
    out[p] = bad.length ? bad : `ok ${a.lowest}`
  }
  const f = {}; const clean = []
  for (const [p, b] of Object.entries(out)) if (typeof b === 'string') clean.push(p); else f[p] = b
  return { width: innerWidth, lang: document.documentElement.lang, clean: clean.length, problems: f }
}
