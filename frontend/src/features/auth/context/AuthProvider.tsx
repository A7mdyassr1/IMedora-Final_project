import { useCallback, useEffect, useState, type ReactNode } from 'react'

import type { AuthUser, LoginCredentials } from '../../../types/auth.types'
import { ApiError } from '../../../services/apiClient'
import { authService } from '../../../services/auth.service'
import { clearSession, getAccessToken, onSessionEnded, saveAccessToken } from '../../../services/session'
import { AuthContext } from './authContextStore'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [isLoading, setIsLoading] = useState(() => getAccessToken() !== null)
  const [restoreFailed, setRestoreFailed] = useState(false)
  const [sessionExpired, setSessionExpired] = useState(false)
  const [signedOut, setSignedOut] = useState(false)
  const [restoreAttempt, setRestoreAttempt] = useState(0)

  useEffect(() => onSessionEnded(() => {
    setUser(null)
    setSessionExpired(true)
  }), [])

  // After a page reload the server, not saved data, says who is signed in.
  useEffect(() => {
    if (!getAccessToken()) return
    let active = true
    authService.currentUser()
      .then((current) => { if (active) { setUser(current); setRestoreFailed(false) } })
      .catch((reason: unknown) => {
        // 401 already ended the session; anything else (server down) can be retried.
        if (active) setRestoreFailed(!(reason instanceof ApiError && reason.status === 401))
      })
      .finally(() => { if (active) setIsLoading(false) })
    return () => { active = false }
  }, [restoreAttempt])

  const retryRestore = useCallback(() => {
    setIsLoading(true)
    setRestoreAttempt((attempt) => attempt + 1)
  }, [])

  const login = useCallback(async (credentials: LoginCredentials) => {
    clearSession()
    const session = await authService.login(credentials)
    saveAccessToken(session.access_token)
    const current = session.user.avatar_url ? await authService.currentUser() : session.user
    setSessionExpired(false)
    setSignedOut(false)
    setRestoreFailed(false)
    setUser(current)
  }, [])

  // The API has no logout endpoint or refresh token: signing out discards the token.
  const logout = useCallback(() => {
    clearSession()
    setSessionExpired(false)
    setSignedOut(true)
    setRestoreFailed(false)
    setUser(null)
  }, [])

  const updateUser = useCallback((next: AuthUser) => setUser(next), [])

  return (
    <AuthContext.Provider value={{ user, isAuthenticated: Boolean(user), isLoading, restoreFailed, sessionExpired, signedOut, retryRestore, login, logout, updateUser }}>
      {children}
    </AuthContext.Provider>
  )
}
