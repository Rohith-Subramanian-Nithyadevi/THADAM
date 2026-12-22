// One table for every screen: its address, who may open it, and where it sits in the menu (DECISIONS C55 a, g).
// The menu, the router and the screens all read this table, so they cannot disagree. The server checks every
// request again; that check is the one that protects data.
import type { Role } from '../api'
import { build, compile, paramNames } from './router'

export type RouteName =
  | 'health' | 'intake' | 'intake_batch' | 'complaint' | 'queue' | 'case' | 'campaigns' | 'monitoring' | 'notices' | 'verify'
  | 'websites' | 'website' | 'identifiers' | 'identifier' | 'evidence'
  | 'today' | 'search' | 'reports' | 'reference'
  | 'rules' | 'audit' | 'users' | 'blacklists'

/** Menu groups in the order of an officer's day (Stage 2 design §3.1). Groups with no screen yet are not shown. */
export type Group = 'today' | 'intake' | 'investigate' | 'review' | 'act' | 'admin'
export const GROUPS: readonly Group[] = ['today', 'intake', 'investigate', 'review', 'act', 'admin']

export interface RouteDef {
  name: RouteName
  path: string
  roles: readonly Role[]
  /** Menu label key and group; a route without one (the case view) is reached from another screen. */
  menu?: { group: Group; label: string }
  /** For a route without its own menu item: the item that stays marked while it is open. */
  under?: RouteName
}

const OFFICERS: readonly Role[] = ['analyst', 'reviewer']
const READERS: readonly Role[] = ['analyst', 'reviewer', 'auditor']
const EVERYONE: readonly Role[] = ['analyst', 'reviewer', 'auditor', 'admin']

// The order here is the menu order.
export const ROUTES: readonly RouteDef[] = [
  // Stage 7 (C59): Today is the home page at "/"; System health moved to /health (the one changed address).
  { name: 'today', path: '/', roles: EVERYONE, menu: { group: 'today', label: 'nav.today' } },
  { name: 'search', path: '/search', roles: READERS, under: 'today' },
  { name: 'intake', path: '/intake', roles: OFFICERS, menu: { group: 'intake', label: 'nav.intake' } },
  { name: 'intake_batch', path: '/intake/:id', roles: OFFICERS, under: 'intake' },
  // Auditors may open a complaint's facts and identifiers (not its text, suspect details or AI reading).
  { name: 'complaint', path: '/complaints/:id', roles: READERS, under: 'intake' },
  { name: 'websites', path: '/websites', roles: READERS, menu: { group: 'investigate', label: 'nav.websites' } },
  { name: 'website', path: '/websites/:id', roles: READERS, under: 'websites' },
  { name: 'identifiers', path: '/identifiers', roles: READERS, menu: { group: 'investigate', label: 'nav.identifiers' } },
  { name: 'identifier', path: '/identifiers/:id', roles: READERS, under: 'identifiers' },
  { name: 'campaigns', path: '/campaigns', roles: READERS, menu: { group: 'investigate', label: 'nav.campaigns' } },
  { name: 'queue', path: '/queue', roles: READERS, menu: { group: 'review', label: 'nav.queue' } },
  { name: 'case', path: '/case/:id', roles: READERS, under: 'queue' },
  { name: 'monitoring', path: '/monitoring', roles: READERS, menu: { group: 'act', label: 'nav.monitoring' } },
  { name: 'notices', path: '/notices', roles: READERS, menu: { group: 'act', label: 'nav.notices' } },
  { name: 'evidence', path: '/evidence', roles: READERS, menu: { group: 'act', label: 'nav.evidence' } },
  { name: 'verify', path: '/verify', roles: READERS, menu: { group: 'act', label: 'nav.verify' } },
  { name: 'reports', path: '/reports', roles: EVERYONE, menu: { group: 'act', label: 'nav.reports' } },
  { name: 'health', path: '/health', roles: EVERYONE, menu: { group: 'admin', label: 'nav.health' } },
  { name: 'rules', path: '/rules', roles: ['reviewer', 'auditor', 'admin'], menu: { group: 'admin', label: 'nav.rules' } },
  { name: 'reference', path: '/reference', roles: ['reviewer', 'auditor', 'admin'], menu: { group: 'admin', label: 'nav.reference' } },
  { name: 'audit', path: '/audit', roles: ['auditor', 'admin'], menu: { group: 'admin', label: 'nav.audit' } },
  { name: 'users', path: '/users', roles: ['admin'], menu: { group: 'admin', label: 'nav.users' } },
  { name: 'blacklists', path: '/blacklists', roles: ['admin'], menu: { group: 'admin', label: 'nav.blacklists' } },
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

/** The menu for one role: groups in order, each with the screens this role may open. */
export function menuFor(role: Role): { group: Group; items: RouteDef[] }[] {
  return GROUPS.map((group) => ({
    group,
    items: ROUTES.filter((r) => r.menu?.group === group && r.roles.includes(role)),
  })).filter((g) => g.items.length > 0)
}
