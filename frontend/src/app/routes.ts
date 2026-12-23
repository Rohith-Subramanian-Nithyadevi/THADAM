// One table for every screen: its address, who may open it, and where it sits in the menu (DECISIONS C55 g;
// redesign 22 Dec: one plain list in the order of the work, no group labels).
// The menu, the router and the screens all read this table, so they cannot disagree. The server checks every
// request again; that check is the one that protects data.
import type { Role } from '../api'
import { build, compile, paramNames } from './router'

export type RouteName =
  | 'health' | 'complaints' | 'intake' | 'intake_batch' | 'complaint' | 'approvals' | 'queue' | 'case' | 'campaigns' | 'monitoring' | 'notices' | 'verify'
  | 'websites' | 'website' | 'identifiers' | 'identifier' | 'evidence'
  | 'today' | 'search' | 'reports' | 'reference'
  | 'rules' | 'audit' | 'users' | 'blacklists'


export interface RouteDef {
  name: RouteName
  path: string
  roles: readonly Role[]
  /** Menu label key; a route without one is reached from another screen. `gap`: records start here, after the daily work. */
  menu?: { label: string; gap?: boolean }
  /** For a route without its own menu item: the item that stays marked while it is open. */
  under?: RouteName
}

const OFFICERS: readonly Role[] = ['analyst', 'reviewer']
const READERS: readonly Role[] = ['analyst', 'reviewer', 'auditor']
const EVERYONE: readonly Role[] = ['analyst', 'reviewer', 'auditor', 'admin']

// The order here is the menu order.
export const ROUTES: readonly RouteDef[] = [
  // The Dashboard is the home page at "/" (its route name stays `today`).
  { name: 'today', path: '/', roles: EVERYONE, menu: { label: 'nav.today' } },
  { name: 'search', path: '/search', roles: READERS, under: 'today' },
  { name: 'complaints', path: '/complaints', roles: READERS, menu: { label: 'nav.intake' } },
  // Upload and the files received; reached from the Upload button on Complaints.
  { name: 'intake', path: '/intake', roles: OFFICERS, under: 'complaints' },
  { name: 'intake_batch', path: '/intake/:id', roles: OFFICERS, under: 'complaints' },
  // Auditors may open a complaint's facts and identifiers (not its text, suspect details or AI reading).
  { name: 'complaint', path: '/complaints/:id', roles: READERS, under: 'complaints' },
  { name: 'approvals', path: '/approvals', roles: ['reviewer'], menu: { label: 'nav.approvals' } },
  // The list of single records from before the redesign: no menu item, its old address still opens it.
  { name: 'queue', path: '/queue', roles: READERS, under: 'complaints' },
  { name: 'websites', path: '/websites', roles: READERS, menu: { label: 'nav.websites' } },
  { name: 'website', path: '/websites/:id', roles: READERS, under: 'websites' },
  { name: 'identifiers', path: '/identifiers', roles: READERS, menu: { label: 'nav.identifiers' } },
  { name: 'identifier', path: '/identifiers/:id', roles: READERS, under: 'identifiers' },
  { name: 'campaigns', path: '/campaigns', roles: READERS, menu: { label: 'nav.campaigns' } },
  { name: 'case', path: '/case/:id', roles: READERS, under: 'complaints' },
  { name: 'monitoring', path: '/monitoring', roles: READERS, menu: { label: 'nav.monitoring' } },
  { name: 'notices', path: '/notices', roles: READERS, menu: { label: 'nav.notices', gap: true } },
  { name: 'evidence', path: '/evidence', roles: READERS, menu: { label: 'nav.evidence' } },
  { name: 'verify', path: '/verify', roles: READERS, under: 'evidence' },
  { name: 'reports', path: '/reports', roles: EVERYONE, menu: { label: 'nav.reports' } },
  { name: 'audit', path: '/audit', roles: ['auditor', 'admin'], menu: { label: 'nav.audit' } },
  { name: 'users', path: '/users', roles: ['admin'], menu: { label: 'nav.users' } },
  // Settings: one menu item, these screens side by side inside it (SETTINGS below).
  { name: 'health', path: '/health', roles: EVERYONE, menu: { label: 'nav.settings' } },
  { name: 'rules', path: '/rules', roles: ['reviewer', 'auditor', 'admin'], under: 'health' },
  { name: 'reference', path: '/reference', roles: ['reviewer', 'auditor', 'admin'], under: 'health' },
  { name: 'blacklists', path: '/blacklists', roles: ['admin'], under: 'health' },
]

const BY_NAME = new Map(ROUTES.map((r) => [r.name, r]))
const MATCHERS = ROUTES.map((r) => ({ route: r, re: compile(r.path), names: paramNames(r.path) }))

export function routeDef(name: RouteName): RouteDef {
  return BY_NAME.get(name)!
}

export function canOpen(role: Role, name: RouteName): boolean {
  return routeDef(name).roles.includes(role)
}

/** The route for a path, with its parameters; null for an address THADAM does not have. */
export function matchRoute(pathname: string): { route: RouteDef; params: Record<string, string> } | null {
  const path = pathname === '' ? '/' : pathname
  for (const m of MATCHERS) {
    const hit = m.re.exec(path)
    if (hit) return { route: m.route, params: Object.fromEntries(m.names.map((n, i) => [n, hit[i + 1]])) }
  }
  return null
}

export function href(name: RouteName, params?: Record<string, string | number>): string {
  return build(routeDef(name).path, params)
}

/** The screens behind the one menu item Settings, in order. */
const SETTINGS: readonly RouteName[] = ['health', 'rules', 'reference', 'blacklists']
export function settingsFor(role: Role, current: RouteName): RouteName[] {
  return SETTINGS.includes(current) ? SETTINGS.filter((n) => canOpen(role, n)) : []
}

/** The menu for one role, in order: only screens this role may open. */
export function menuFor(role: Role): RouteDef[] {
  return ROUTES.filter((r) => r.menu && r.roles.includes(role))
}
