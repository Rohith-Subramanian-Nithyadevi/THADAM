// THADAM's own small router (DECISIONS C55 f, replaces the page-in-state code of D22).
// The address bar is the state: path picks the screen, the query string holds filters and tabs, so reload, Back and a
// copied link all land on the same view. No package: about 20 flat routes do not need one.
import { useSyncExternalStore, type AnchorHTMLAttributes, type MouseEvent, type ReactNode } from 'react'
import { createElement } from 'react'

type Listener = () => void
const listeners = new Set<Listener>()

function notify() {
  for (const l of listeners) l()
}

function subscribe(l: Listener) {
  listeners.add(l)
  if (listeners.size === 1) window.addEventListener('popstate', notify)
  return () => {
    listeners.delete(l)
    if (listeners.size === 0) window.removeEventListener('popstate', notify)
  }
}

const snapshot = () => window.location.pathname + window.location.search

/** The current path and query string; components re-render when either changes. */
export function useLocation(): { pathname: string; search: URLSearchParams } {
  const href = useSyncExternalStore(subscribe, snapshot, snapshot)
  const q = href.indexOf('?')
  return { pathname: q < 0 ? href : href.slice(0, q), search: new URLSearchParams(q < 0 ? '' : href.slice(q)) }
}

/** Go to a path inside THADAM. `replace` changes the current history entry instead of adding one. */
export function navigate(to: string, opts: { replace?: boolean } = {}) {
  if (to === snapshot()) return
  if (opts.replace) window.history.replaceState(null, '', to)
  else window.history.pushState(null, '', to)
  notify()
}

/** Changes some query-string values of the current page; null or '' removes a value. Replaces the history entry,
 *  so typing in a filter does not fill the Back button with every letter. */
export function setSearch(values: Record<string, string | number | null | undefined>, opts: { push?: boolean } = {}) {
  const params = new URLSearchParams(window.location.search)
  for (const [k, v] of Object.entries(values)) {
    if (v === null || v === undefined || v === '') params.delete(k)
    else params.set(k, String(v))
  }
  const qs = params.toString()
  navigate(window.location.pathname + (qs ? `?${qs}` : ''), { replace: !opts.push })
}

// ---------------------------------------------------------------- matching

/** A pattern like `/case/:id`. Every parameter in THADAM is a record or item number: 1 to 15 digits. */
export function compile(pattern: string): RegExp {
  const body = pattern.replace(/\/+$/, '').split('/').map((part) => (part.startsWith(':') ? '(\\d{1,15})' : part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).join('/')
  return new RegExp(`^${body}/*$`)
}

export function paramNames(pattern: string): string[] {
  return pattern.split('/').filter((p) => p.startsWith(':')).map((p) => p.slice(1))
}

/** Fills a pattern's parameters: build('/case/:id', { id: 12 }) = '/case/12'. */
export function build(pattern: string, params: Record<string, string | number> = {}): string {
  return pattern.replace(/:([a-z]+)/g, (_, name: string) => {
    const v = params[name]
    if (v === undefined) throw new Error(`missing route parameter ${name}`)
    return encodeURIComponent(String(v))
  }) || '/'
}

// ---------------------------------------------------------------- links

type LinkProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> & { to: string; replace?: boolean; children?: ReactNode }

/** A normal link (works with middle-click, Ctrl-click and "open in new tab"); a plain left click stays in the page. */
export function Link({ to, replace, onClick, children, ...rest }: LinkProps) {
  const click = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e)
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    navigate(to, { replace })
  }
  return createElement('a', { ...rest, href: to, onClick: click }, children)
}
