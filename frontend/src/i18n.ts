import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './locales/en.json'
import ta from './locales/ta.json'

export type Lang = 'en' | 'ta'
export const LANGUAGE_KEY = 'thadam.language'

function savedLanguage(): Lang {
  try {
    return localStorage.getItem(LANGUAGE_KEY) === 'ta' ? 'ta' : 'en'
  } catch {
    return 'en'
  }
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, ta: { translation: ta } },
  lng: savedLanguage(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false }, // React already escapes text
  initAsync: false,
})

document.documentElement.lang = i18n.language
i18n.on('languageChanged', (lng) => {
  document.documentElement.lang = lng
})

export async function setLanguage(lang: Lang): Promise<void> {
  await i18n.changeLanguage(lang)
  try {
    localStorage.setItem(LANGUAGE_KEY, lang)
  } catch {
    // Private mode or storage blocked: the switch still works for this visit.
  }
}

export default i18n
