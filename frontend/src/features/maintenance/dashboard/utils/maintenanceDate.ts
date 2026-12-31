import type { Language } from '../../../../locales/translations'
import { getLanguageLocale } from '../../../../locales/direction.utils'

/** Calendar date in the user's local timezone, formatted like API date fields. */
export function getLocalDateString(date = new Date()): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

/** Converts an ISO timestamp or YYYY-MM-DD string into a local calendar YYYY-MM-DD key. */
export function toLocalDateKey(value: string): string | null {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const parsed = new Date(value)
  if (!Number.isFinite(parsed.getTime())) return null
  return getLocalDateString(parsed)
}

/** Whole calendar days overdue, without DST or timezone-offset arithmetic. */
export function getCalendarDaysOverdue(dueDate: string, today = getLocalDateString()): number {
  const [dueYear, dueMonth, dueDay] = dueDate.split('-').map(Number)
  const [todayYear, todayMonth, todayDay] = today.split('-').map(Number)
  const dueUtc = Date.UTC(dueYear, dueMonth - 1, dueDay)
  const todayUtc = Date.UTC(todayYear, todayMonth - 1, todayDay)
  return Math.max(0, Math.floor((todayUtc - dueUtc) / 86_400_000))
}

export function formatMaintenanceDate(date: string, language: Language = 'ar'): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString(getLanguageLocale(language), {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  })
}
