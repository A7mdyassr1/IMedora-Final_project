import { createContext } from 'react'
import type { NotificationPreferences, ThemePreference } from './preferencesStore'

export type PreferencesContextValue = {
  theme: ThemePreference
  setTheme: (theme: ThemePreference) => void
  notifications: NotificationPreferences
  saveNotifications: (next: NotificationPreferences) => void
}

export const PreferencesContext = createContext<PreferencesContextValue | null>(null)
