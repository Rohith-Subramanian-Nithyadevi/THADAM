// The frame around every screen (redesign 22 Dec): the menu and the signed-in officer on the left, one line on top (search,
// internet mode, text size, language), the work area and the footer. Below 900 px the menu folds behind a button.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me, NetworkMode } from '../api'
import { setLanguage, type Lang } from '../i18n'
import { Fingerprint } from '../ui/Fingerprint'
import { Info } from '../ui/Info'
import { Link, navigate, useLocation } from './router'
import { canOpen, href, menuFor, routeDef, settingsFor, type RouteName } from './routes'

interface Props {
  networkMode: NetworkMode | null // null until the server has answered: never guessed
  me: Me | null // null: nobody signed in, so no menu
  current: RouteName
  onSignOut: () => void
  children: ReactNode
}

const LANGS: Lang[] = ['en', 'ta']
// The name in Tamil ("trace"), as on the pitch deck: a name, so it is the same in both languages.
const NAME_TA = 'தடம்'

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

  const navRef = useRef<HTMLElement>(null)
  const [open, setOpen] = useState(false) // the folded menu on small screens
  useEffect(() => setOpen(false), [current])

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

  const lang = (
    <div className="lang" role="group" aria-label={t('lang.label')}>
      {LANGS.map((l) => (
        <button key={l} type="button" lang={l} aria-pressed={i18n.language === l} onClick={() => void setLanguage(l)}>
          {t(`lang.${l}`)}
        </button>
      ))}
    </div>
  )
  const textSize = (
    <div className="tsize" role="group" aria-label={t('a11y.text_size')}>
      {TEXT_SIZES.map((s) => (
        <button key={s} type="button" className={`ts-${s}`} aria-pressed={size === s}
          aria-label={t(`a11y.size_${s}`)} onClick={() => setSize(s)}>{TEXT_GLYPH[s]}</button>
      ))}
    </div>
  )
  const foot = <footer>{footer.join(' · ')}</footer>

  if (!me) {
    return (
      <div className="app out">
        <a className="skip" href="#work">{t('nav.skip')}</a>
        <div className="hello">
          <Fingerprint variant="mark" className="mark" />
          <span className="word">{t('app.name')}</span>
          <span className="word-ta" lang="ta">{NAME_TA}</span>
          <span className="sub">{t('app.tagline')}</span>
          <Fingerprint variant="full" className="print" draw />
        </div>
        <div className="col">
          <header className="band out-band"><div className="who">{textSize}{lang}</div></header>
          <main id="work" className="centre" tabIndex={-1}>{children}</main>
          {foot}
        </div>
      </div>
    )
  }

  const settings = settingsFor(me.role, current)
  return (
    <div className="app in">
      <a className="skip" href="#work">{t('nav.skip')}</a>
      <div className="side" data-open={open}>
        <div className="brand"><Fingerprint variant="mark" /><span className="word">{t('app.name')}</span><Info about={t('app.name')}><p>{t('app.tagline')}</p></Info></div>
        <button type="button" className="menu-btn" aria-expanded={open} aria-controls="menu" onClick={() => setOpen((o) => !o)}>{t('nav.menu')}</button>
        <nav id="menu" ref={navRef} aria-label={t('nav.label')}>
          {menuFor(me.role).map((r) => (
            <Link key={r.name} to={r.path} className={r.menu!.gap ? 'gap' : undefined} aria-current={r.name === marked ? 'page' : undefined}>
              <span>{t(r.menu!.label)}</span>
            </Link>
          ))}
        </nav>
        <div className="account" role="group" aria-label={t('header.account')}>
          <b>{me.display_name}</b>
          <span>{t(`roles.${me.role}`)}</span>
          <button type="button" onClick={onSignOut}>{t('header.sign_out')}</button>
        </div>
      </div>
      <div className="col">
        <header className="band">
          {canOpen(me.role, 'search') && <SearchBox />}
          <div className="who">
            {networkMode && (
              <Link to={href('health')} className="mode" aria-label={`${t('nav.mode')}: ${t(`health.net.${networkMode}`)}`}>{t(`health.net.${networkMode}`)}</Link>
            )}
            {textSize}
            {lang}
          </div>
        </header>
        {networkMode === 'lab' && (
          <div className="lab">
            <b>{t('lab.title')}</b> {t('lab.text')}
          </div>
        )}
        <main id="work" ref={mainRef} tabIndex={-1}>
          {settings.length > 1 && (
            <div role="navigation" aria-label={t('nav.settings')} className="subnav">
              {settings.map((n) => <Link key={n} to={href(n)} aria-current={n === current ? 'page' : undefined}>{t(`nav.${n}`)}</Link>)}
            </div>
          )}
          {children}
        </main>
        {foot}
      </div>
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
      <button type="submit" className="out">{t('search.go')}</button>
    </form>
  )
}
