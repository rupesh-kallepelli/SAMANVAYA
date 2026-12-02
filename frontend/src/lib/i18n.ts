/**
 * Citizen-facing strings for English + the 22 scheduled languages of India.
 * en / hi / te are hand-written; the rest are machine-translated by scripts/translate_locales.py (Gemini) and
 * validated for keys, placeholders and script. Staff interfaces are English.
 */
import { LANGUAGES, type Language } from './languages'
import locales from './locales.json'

export { LANGUAGES, type Language }

const DICTS = locales as Record<string, Record<string, string>>

export function t(lang: string, key: string): string {
  return DICTS[lang]?.[key] ?? DICTS.en[key] ?? key
}

export function languageInfo(code: string): Language {
  return LANGUAGES.find((l) => l.code === code) ?? LANGUAGES[0]
}

export function speechLang(code: string) {
  return languageInfo(code).speech
}

/** Languages most used in the demo city, shown as quick buttons; all others are in the dropdown. */
export const QUICK_LANGUAGES = ['en', 'hi', 'te']
