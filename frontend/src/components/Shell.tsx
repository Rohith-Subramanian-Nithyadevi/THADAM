import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { NetworkMode } from '../api'
import { setLanguage, type Lang } from '../i18n'

interface Props {
  networkMode: NetworkMode | null // null until the server has answered: never guessed
  children: ReactNode
}

const LANGS: Lang[] = ['en', 'ta']

export default function Shell({ networkMode, children }: Props) {
  const { t, i18n } = useTranslation()
  const footer = [
    t('footer.local'),
    networkMode ? t(`footer.internet_${networkMode}`) : null,
    t('footer.human'),
  ].filter(Boolean)

  return (
    <div className="app">
      <header className="band">
        <div className="brand">
          <span className="word">{t('app.name')}</span>
          <span className="sub">{t('app.tagline')}</span>
        </div>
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
      </header>
      {networkMode === 'lab' && (
        <div className="lab">
          <b>{t('lab.title')}</b> {t('lab.text')}
        </div>
      )}
      <div className="main-wrap">
        {/* F00: only the screen that works is listed (no menu item for a feature that does not work). */}
        <nav aria-label={t('nav.label')}>
          <div className="sect">{t('nav.admin')}</div>
          <a href="/" aria-current="page">
            <span className="n" />
            <span>{t('nav.health')}</span>
          </a>
        </nav>
        <main>{children}</main>
      </div>
      <footer>{footer.join(' · ')}</footer>
    </div>
  )
}
