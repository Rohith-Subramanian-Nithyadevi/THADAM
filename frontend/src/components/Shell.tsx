import type { MouseEvent, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Me, NetworkMode } from '../api'
import { setLanguage, type Lang } from '../i18n'

export type Page = 'health' | 'users' | 'intake' | 'queue' | 'case' | 'blacklists' | 'campaigns' | 'monitoring' | 'verify' | 'rules' | 'notices' | 'audit'

interface Props {
  networkMode: NetworkMode | null // null until the server has answered: never guessed
  me: Me | null // null: nobody signed in, so no menu
  page: Page
  onNavigate: (page: Page) => void
  onSignOut: () => void
  children: ReactNode
}

const LANGS: Lang[] = ['en', 'ta']

export default function Shell({ networkMode, me, page, onNavigate, onSignOut, children }: Props) {
  const { t, i18n } = useTranslation()
  const footer = [
    t('footer.local'),
    networkMode ? t(`footer.internet_${networkMode}`) : null,
    t('footer.human'),
  ].filter(Boolean)

  // Only screens that work for this role are listed (no menu item for a feature that does not work).
  type Item = { page: Page; href: string; label: string }
  const work: Item[] = me && (me.role === 'analyst' || me.role === 'reviewer')
    ? [{ page: 'intake', href: '/intake', label: t('nav.intake') }, { page: 'queue', href: '/queue', label: t('nav.queue') }, { page: 'campaigns', href: '/campaigns', label: t('nav.campaigns') }, { page: 'monitoring', href: '/monitoring', label: t('nav.monitoring') }, { page: 'notices', href: '/notices', label: t('nav.notices') }, { page: 'verify', href: '/verify', label: t('nav.verify') }]
    : me?.role === 'auditor' ? [{ page: 'queue', href: '/queue', label: t('nav.queue') }, { page: 'campaigns', href: '/campaigns', label: t('nav.campaigns') }, { page: 'monitoring', href: '/monitoring', label: t('nav.monitoring') }, { page: 'notices', href: '/notices', label: t('nav.notices') }, { page: 'verify', href: '/verify', label: t('nav.verify') }] : []
  const admin: Item[] = me
    ? [
        { page: 'health', href: '/', label: t('nav.health') },
        ...(me.role !== 'analyst' ? [{ page: 'rules' as Page, href: '/rules', label: t('nav.rules') }] : []),
        ...(me.role === 'auditor' || me.role === 'admin' ? [{ page: 'audit' as Page, href: '/audit', label: t('nav.audit') }] : []),
        ...(me.role === 'admin' ? [
          { page: 'users' as Page, href: '/users', label: t('nav.users') },
          { page: 'blacklists' as Page, href: '/blacklists', label: t('nav.blacklists') },
        ] : []),
      ]
    : []
  const link = (item: Item) => (
    <a
      key={item.page}
      href={item.href}
      aria-current={item.page === page || (item.page === 'queue' && page === 'case') ? 'page' : undefined}
      onClick={(e) => go(e, item.page)}
    >
      <span>{item.label}</span>
    </a>
  )

  const go = (e: MouseEvent<HTMLAnchorElement>, to: Page) => {
    e.preventDefault()
    onNavigate(to)
  }

  return (
    <div className="app">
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
          <div className="lang" role="group" aria-label={t('lang.label')}>
            {LANGS.map((lang) => (
              <button
                key={lang}
                type="button"
                lang={lang}
                aria-pressed={i18n.language === lang}
                onClick={() => void setLanguage(lang)}
              >
                {t(`lang.${lang}`)}
              </button>
            ))}
          </div>
        </div>
      </header>
      {networkMode === 'lab' && (
        <div className="lab">
          <b>{t('lab.title')}</b> {t('lab.text')}
        </div>
      )}
      {me ? (
        <div className="main-wrap">
          <nav aria-label={t('nav.label')}>
            {work.map(link)}
            <div className={work.length ? 'sect gap' : 'sect'}>{t('nav.admin')}</div>
            {admin.map(link)}
          </nav>
          <main>{children}</main>
        </div>
      ) : (
        <main className="centre">{children}</main>
      )}
      <footer>{footer.join(' · ')}</footer>
    </div>
  )
}
