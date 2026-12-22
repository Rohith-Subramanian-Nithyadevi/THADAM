// The frame around every screen: header (name, officer, sign-out, text size, language), LAB strip, the grouped menu
// from the route table, the work area and the footer (C48, C49, C50, C55 a). The header and footer are as before;
// the menu now shows the screens in labelled groups in the order of an officer's day.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me, NetworkMode } from '../api'
import { setLanguage, type Lang } from '../i18n'
import { Link, navigate, useLocation } from './router'
import { canOpen, href, menuFor, routeDef, type RouteName } from './routes'

interface Props {
  networkMode: NetworkMode | null // null until the server has answered: never guessed
  me: Me | null // null: nobody signed in, so no menu
  current: RouteName
  onSignOut: () => void
  children: ReactNode
}

const LANGS: Lang[] = ['en', 'ta']

// Text size: three steps for the work area (menu and header stay put), remembered on this computer.
const TEXT_SIZES = ['m', 'l', 'xl'] as const
type TextSize = (typeof TEXT_SIZES)[number]
const TEXT_ZOOM: Record<TextSize, number> = { m: 1, l: 1.125, xl: 1.25 }
const TEXT_GLYPH: Record<TextSize, string> = { m: 'A', l: 'A+', xl: 'A++' }
export const TEXT_SIZE_KEY = 'thadam.textsize'
function savedTextSize(): TextSize {
  try {
    const v = localStorage.getItem(TEXT_SIZE_KEY)
    return v === 'l' || v === 'xl' ? v : 'm'
  } catch {
    return 'm'
  }
}

export default function Shell({ networkMode, me, current, onSignOut, children }: Props) {
  const { t, i18n } = useTranslation()
  const [size, setSize] = useState<TextSize>(savedTextSize)
  useEffect(() => {
    document.documentElement.style.setProperty('--text-zoom', String(TEXT_ZOOM[size]))
    try { localStorage.setItem(TEXT_SIZE_KEY, size) } catch { /* storage blocked: works for this visit */ }
  }, [size])

  // The menu item that stays marked: the screen itself, or the one it belongs to (a case belongs to the queue).
  const marked = routeDef(current).under ?? current

  // On a phone the menu is one row that scrolls sideways; keep the current screen's item in view.
  const navRef = useRef<HTMLElement>(null)
  useEffect(() => {
    const nav = navRef.current
    if (!nav || nav.scrollWidth <= nav.clientWidth) return
    const here = nav.querySelector<HTMLElement>('[aria-current="page"]')
    if (here) nav.scrollLeft = Math.max(0, here.offsetLeft - nav.offsetLeft - 16)
  }, [marked, i18n.language])

  // After a menu choice, keyboard and screen reader users land at the start of the new screen, not back in the menu.
  const mainRef = useRef<HTMLElement>(null)
  const firstRender = useRef(true)
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false
      return
    }
    if (navRef.current?.contains(document.activeElement)) mainRef.current?.focus({ preventScroll: true })
  }, [current])

  const footer = [t('footer.local'), networkMode ? t(`footer.internet_${networkMode}`) : null, t('footer.human')].filter(Boolean)

  // Only screens that work for this role are listed (no menu item for a feature that does not work).
  const groups = me ? menuFor(me.role) : []

  return (
    <div className="app">
      <a className="skip" href="#work">{t('nav.skip')}</a>
      <header className="band">
        <div className="brand">
          <span className="word">{t('app.name')}</span>
          <span className="sub">{t('app.tagline')}</span>
        </div>
        <div className="who">
          {me && (
            <>
              <span className="me">
                <span>{me.display_name}</span> <span className="role" aria-hidden="true">·</span>{' '}
                <span className="role">{t(`roles.${me.role}`)}</span>
              </span>
              <button type="button" className="out" onClick={onSignOut}>
                {t('header.sign_out')}
              </button>
            </>
          )}
          <div className="tsize" role="group" aria-label={t('a11y.text_size')}>
            {TEXT_SIZES.map((s) => (
              <button key={s} type="button" className={`ts-${s}`} aria-pressed={size === s}
                aria-label={t(`a11y.size_${s}`)} onClick={() => setSize(s)}>{TEXT_GLYPH[s]}</button>
            ))}
          </div>
          <div className="lang" role="group" aria-label={t('lang.label')}>
            {LANGS.map((lang) => (
              <button key={lang} type="button" lang={lang} aria-pressed={i18n.language === lang} onClick={() => void setLanguage(lang)}>
                {t(`lang.${lang}`)}
              </button>
            ))}
          </div>
        </div>
      </header>
      {me && canOpen(me.role, 'search') && <SearchBox />}
      {networkMode === 'lab' && (
        <div className="lab">
          <b>{t('lab.title')}</b> {t('lab.text')}
        </div>
      )}
      {me ? (
        <div className="main-wrap">
          <nav ref={navRef} aria-label={t('nav.label')}>
            {groups.map(({ group, items }, i) => (
              <div key={group} className="nav-group">
                <div className={i > 0 ? 'sect gap' : 'sect'}>{t(`nav.group.${group}`)}</div>
                {items.map((r) => (
                  <Link key={r.name} to={r.path} aria-current={r.name === marked ? 'page' : undefined}>
                    <span>{t(r.menu!.label)}</span>
                  </Link>
                ))}
              </div>
            ))}
          </nav>
          <main id="work" ref={mainRef} tabIndex={-1}>{children}</main>
        </div>
      ) : (
        <main id="work" className="centre" tabIndex={-1}>{children}</main>
      )}
      <footer>{footer.join(' · ')}</footer>
    </div>
  )
}

/** Stage 7 (B8): one box that searches acknowledgement numbers, websites, identifiers, notices and campaigns. The text
 * goes into the address of the results page; nothing is searched while typing. */
function SearchBox() {
  const { t } = useTranslation()
  const { pathname, search } = useLocation()
  const here = pathname === href('search') ? search.get('q') ?? '' : ''
  const [text, setText] = useState(here)
  useEffect(() => setText(here), [here])
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const q = text.trim()
    if (q.length < 2) return
    navigate(`${href('search')}?${new URLSearchParams({ q }).toString()}`)
  }
  return (
    <form role="search" className="gsearch" onSubmit={submit} aria-label={t('search.label')}>
      <label htmlFor="g-search" className="sr-only">{t('search.label')}</label>
      <input id="g-search" type="search" className="field" value={text} maxLength={200} autoComplete="off"
        placeholder={t('search.placeholder')} onChange={(e) => setText(e.target.value)} />
      <button type="submit" className="act">{t('search.go')}</button>
    </form>
  )
}
