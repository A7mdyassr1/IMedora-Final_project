export type ThemePreference = 'light' | 'dark' | 'system'
export type NotificationPreferenceKey = 'maintenanceReminders' | 'ticketAssignments' | 'overdueMaintenance' | 'qaReminders' | 'riskAlerts' | 'systemNotifications'
export type NotificationPreferences = Record<NotificationPreferenceKey, boolean>
export type DateFormatPreference = 'DD/MM/YYYY' | 'MM/DD/YYYY' | 'YYYY-MM-DD'
export type RegionalPreferences = { dateFormat: DateFormatPreference; hourCycle: '12' | '24'; weekStartsOn: 'sunday' | 'monday' | 'saturday' }
export type SavedPreferences = { theme: ThemePreference; notifications: NotificationPreferences; regional: RegionalPreferences }

const STORAGE_KEY = 'imedora.preferences.v1'
export const DEFAULT_NOTIFICATIONS: NotificationPreferences = {
  maintenanceReminders: true, ticketAssignments: true, overdueMaintenance: true,
  qaReminders: true, riskAlerts: true, systemNotifications: true,
}
export const DEFAULT_REGIONAL: RegionalPreferences = { dateFormat: 'DD/MM/YYYY', hourCycle: '24', weekStartsOn: 'saturday' }

export function readSavedPreferences(): Partial<SavedPreferences> {
  if (typeof window === 'undefined') return {}
  try { return JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<SavedPreferences> } catch { return {} }
}

export function getNotificationPreferences(): NotificationPreferences {
  return { ...DEFAULT_NOTIFICATIONS, ...readSavedPreferences().notifications }
}

export function persistPreferences(value: SavedPreferences) {
  try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(value)) } catch { /* Preferences remain active for this session if storage is unavailable. */ }
}

export function applyThemePreference(theme: ThemePreference, systemDark: boolean, root: Pick<HTMLElement, 'classList' | 'dataset' | 'style'>) {
  const dark = theme === 'dark' || (theme === 'system' && systemDark)
  root.classList.toggle('dark', dark)
  root.dataset.theme = theme
  root.style.colorScheme = dark ? 'dark' : 'light'
  return dark
}

export function formatRegionalPreview(preferences: RegionalPreferences, language: 'ar' | 'en', value = '2026-12-24T15:30:00Z') {
  const date = new Date(value)
  const year = String(date.getUTCFullYear())
  const month = String(date.getUTCMonth() + 1).padStart(2, '0')
  const day = String(date.getUTCDate()).padStart(2, '0')
  const dateParts = { DD: day, MM: month, YYYY: year }
  const formattedDate = preferences.dateFormat.split('/').map((part) => dateParts[part as keyof typeof dateParts]).join('/')
  const time = new Intl.DateTimeFormat(language === 'ar' ? 'ar-EG' : 'en-US', {
    hour: 'numeric', minute: '2-digit', hourCycle: preferences.hourCycle === '12' ? 'h12' : 'h23', timeZone: 'UTC',
  }).format(date)
  return { date: preferences.dateFormat === 'YYYY-MM-DD' ? `${year}-${month}-${day}` : formattedDate, time }
}
