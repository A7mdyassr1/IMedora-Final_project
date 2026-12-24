import { createContext } from 'react'
import type { NotificationPreferenceKey, NotificationPreferences, RegionalPreferences, ThemePreference } from './preferencesStore'

export type PreferencesContextValue = {
  theme: ThemePreference
  setTheme: (theme: ThemePreference) => void
  notifications: NotificationPreferences
  setNotification: (key: NotificationPreferenceKey, enabled: boolean) => void
  regional: RegionalPreferences
  setRegional: (patch: Partial<RegionalPreferences>) => void
}

export const PreferencesContext = createContext<PreferencesContextValue | null>(null)
