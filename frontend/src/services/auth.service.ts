import type { AuthSession, AuthUser, LoginCredentials } from '../types/auth.types'
import { apiBlob, apiGet, apiRequest, apiSend, apiUpload } from './apiClient'
import { getAccessToken } from './session'

/** `avatar_url` points to a private file: replace it with an object URL the page can show. */
async function withAvatar(user: AuthUser): Promise<AuthUser> {
  if (!user.avatar_url) return user
  const avatar = await apiBlob('/auth/me/avatar').then((blob) => URL.createObjectURL(blob)).catch(() => null)
  return { ...user, avatar_url: avatar }
}

export const authService = {
  login: (credentials: LoginCredentials) => apiSend<AuthSession>('POST', '/auth/login', {
    identifier: credentials.identifier.trim(),
    password: credentials.password,
  }),
  /** Ends this sign-in on the server too. Call it BEFORE the token is removed here. Signing out never waits for it or fails
   *  with it: without the server the token still leaves this browser. */
  logout: () => {
    if (!getAccessToken()) return
    void apiRequest<void>('/auth/logout', { method: 'POST', keepalive: true }).catch(() => undefined)
  },
  /** Asks an administrator for a new password. The answer is the same whether or not the account exists. */
  requestPasswordReset: (identifier: string) => apiSend<{ message: string }>('POST', '/auth/forgot-password', { identifier: identifier.trim() }),
  changePassword: (current_password: string, new_password: string) =>
    apiSend<void>('POST', '/auth/change-password', { current_password, new_password }),
  uploadAvatar: async (file: File) => withAvatar(await apiUpload<AuthUser>('/auth/me/avatar', file)),
  deleteAvatar: () => apiSend<void>('DELETE', '/auth/me/avatar'),
  currentUser: async () => withAvatar(await apiGet<AuthUser>('/auth/me')),
}
