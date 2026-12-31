import type { Language } from '../locales/translations'

const reported = new Set<string>()

/**
 * The entry of a map for a value that came from the server. The types promise a known value, but the server may be an
 * older or newer version: an unknown or missing value is written to the console once and gives `undefined`, so the
 * caller shows a neutral text and one bad row never breaks a page.
 */
export function lookup<T>(map: Readonly<Record<string, T>>, value: unknown, what: string): T | undefined {
  if (typeof value === 'string' && Object.hasOwn(map, value)) return map[value]
  reportUnknown(value, what)
  return undefined
}

export function reportUnknown(value: unknown, what: string): void {
  const problem = `IMedora: ${value === undefined || value === null ? 'missing' : 'unknown'} ${what}`
  const key = `${problem} ${String(value)}`
  if (reported.has(key)) return
  reported.add(key)
  console.warn(problem, value)
}

export const unknownText = (language: Language) => language === 'ar' ? 'غير معروف' : 'Unknown'

/** The neutral text for a value no label exists for (also written to the console). */
export function unknownValue(value: unknown, what: string, language: Language): string {
  reportUnknown(value, what)
  return unknownText(language)
}
