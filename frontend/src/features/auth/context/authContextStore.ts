import { createContext } from 'react'

import type { AuthUser, LoginCredentials } from '../../../types/auth.types'

export interface AuthContextType {
  user: AuthUser | null
  isAuthenticated: boolean
  isLoading: boolean
  /** A saved sign-in could not be checked because the server did not answer. */
  restoreFailed: boolean
  sessionExpired: boolean
  /** The user signed out on this page (a session that expired does not count). */
  signedOut: boolean
  retryRestore: () => void
  login: (credentials: LoginCredentials) => Promise<void>
  logout: () => void
  /** After the user changed their own profile (photo). */
  updateUser: (user: AuthUser) => void
}

export const AuthContext = createContext<AuthContextType | undefined>(undefined)
