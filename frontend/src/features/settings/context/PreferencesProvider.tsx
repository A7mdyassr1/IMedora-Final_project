import { useCallback, useLayoutEffect, useMemo, useState, type ReactNode } from 'react'
import { applyThemePreference, DEFAULT_NOTIFICATIONS, DEFAULT_REGIONAL, persistPreferences, readSavedPreferences, type NotificationPreferenceKey, type NotificationPreferences, type RegionalPreferences, type ThemePreference } from './preferencesStore'
import { PreferencesContext } from './preferencesContext'

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [saved] = useState(readSavedPreferences)
  const [theme, setThemeState] = useState<ThemePreference>(() => ['light', 'dark', 'system'].includes(String(saved.theme)) ? saved.theme as ThemePreference : 'light')
  const [notifications, setNotifications] = useState<NotificationPreferences>(() => ({ ...DEFAULT_NOTIFICATIONS, ...(saved.notifications && typeof saved.notifications === 'object' ? saved.notifications as Partial<NotificationPreferences> : {}) }))
  const [regional, setRegionalState] = useState<RegionalPreferences>(() => ({ ...DEFAULT_REGIONAL, ...(saved.regional && typeof saved.regional === 'object' ? saved.regional as Partial<RegionalPreferences> : {}) }))

  useLayoutEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => {
      applyThemePreference(theme, media.matches, document.documentElement)
      persistPreferences({ theme, notifications, regional })
    }
    apply()
    if (theme !== 'system') return
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [theme, notifications, regional])

  const setTheme = useCallback((next: ThemePreference) => setThemeState(next), [])
  const setNotification = useCallback((key: NotificationPreferenceKey, enabled: boolean) => setNotifications((current) => ({ ...current, [key]: enabled })), [])
  const setRegional = useCallback((patch: Partial<RegionalPreferences>) => setRegionalState((current) => ({ ...current, ...patch })), [])
  const value = useMemo(() => ({ theme, setTheme, notifications, setNotification, regional, setRegional }), [theme, setTheme, notifications, setNotification, regional, setRegional])
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>
}
