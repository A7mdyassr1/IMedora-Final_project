export type ThemePreference = 'light' | 'dark' | 'system'
export type NotificationPreferenceKey = 'maintenanceReminders' | 'ticketAssignments' | 'overdueMaintenance' | 'qaReminders' | 'riskAlerts' | 'systemNotifications'
export type NotificationPreferences = Record<NotificationPreferenceKey, boolean>
export type SavedPreferences = { theme: ThemePreference; notifications: NotificationPreferences }

const STORAGE_KEY = 'imedora.preferences.v1'
export const DEFAULT_NOTIFICATIONS: NotificationPreferences = {
  maintenanceReminders: true, ticketAssignments: true, overdueMaintenance: true,
  qaReminders: true, riskAlerts: true, systemNotifications: true,
}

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
