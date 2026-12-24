import type { AuthSession, AuthUser, LoginCredentials } from '../types/auth.types'
import { apiBlob, apiGet, apiSend } from './apiClient'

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
  currentUser: async () => withAvatar(await apiGet<AuthUser>('/auth/me')),
}
