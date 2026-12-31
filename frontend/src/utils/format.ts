import type { Language } from '../locales/translations'
import { getLanguageLocale } from '../locales/direction.utils'

/** A calendar date "YYYY-MM-DD" (no time zone shift), or a timestamp. */
export function formatDay(value: string | null | undefined, language: Language): string {
  if (!value) return '—'
  const date = new Date(value.length === 10 ? `${value}T00:00:00` : value)
  return Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat(getLanguageLocale(language), { dateStyle: 'medium' }).format(date) : '—'
}

export function formatMoment(value: string | null | undefined, language: Language): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat(getLanguageLocale(language), { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

export const formatNumber = (value: number, language: Language) => new Intl.NumberFormat(getLanguageLocale(language)).format(value)

/** Money arrives as an exact decimal string and is never turned into a floating-point number. */
export function formatMoney(value: string | null | undefined, currency: string | null | undefined, language: Language): string {
  if (value === null || value === undefined) return '—'
  const format = new Intl.NumberFormat(getLanguageLocale(language), { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  const amount = format.format(value as unknown as number) // Intl accepts decimal strings exactly
  const name = currency === 'EGP' && language === 'ar' ? 'ج.م' : currency ?? ''
  return `${amount} ${name}`.trim()
}

export const todayText = () => {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}
