import { useCallback, useLayoutEffect, useMemo, useState, type ReactNode } from 'react'
import { applyThemePreference, DEFAULT_NOTIFICATIONS, persistPreferences, readSavedPreferences, type NotificationPreferences, type ThemePreference } from './preferencesStore'
import { PreferencesContext } from './preferencesContext'

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [saved] = useState(readSavedPreferences)
  const [theme, setThemeState] = useState<ThemePreference>(() => ['light', 'dark', 'system'].includes(String(saved.theme)) ? saved.theme as ThemePreference : 'light')
  const [notifications, setNotifications] = useState<NotificationPreferences>(() => ({ ...DEFAULT_NOTIFICATIONS, ...(saved.notifications && typeof saved.notifications === 'object' ? saved.notifications as Partial<NotificationPreferences> : {}) }))

  useLayoutEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => {
      applyThemePreference(theme, media.matches, document.documentElement)
      persistPreferences({ theme, notifications })
    }
    apply()
    if (theme !== 'system') return
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [theme, notifications])

  const setTheme = useCallback((next: ThemePreference) => setThemeState(next), [])
  const saveNotifications = useCallback((next: NotificationPreferences) => setNotifications(next), [])
  const value = useMemo(() => ({ theme, setTheme, notifications, saveNotifications }), [theme, setTheme, notifications, saveNotifications])
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>
}
