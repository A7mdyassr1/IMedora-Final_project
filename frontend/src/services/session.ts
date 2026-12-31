/** Access token of the signed-in user. Kept in sessionStorage: it ends with the browser tab. */
const TOKEN_KEY = 'imedora.session.token'
const SESSION_PREFIX = 'imedora.session.'

type EndedListener = () => void
const endedListeners = new Set<EndedListener>()

export function getAccessToken(): string | null {
  return typeof sessionStorage === 'undefined' ? null : sessionStorage.getItem(TOKEN_KEY)
}

export function saveAccessToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token)
}

/** Removes the token and everything else stored for this sign-in (such as the assistant's chats). */
export function clearSession(): void {
  if (typeof sessionStorage === 'undefined') return
  const keys = Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index))
  for (const key of keys) {
    if (key?.startsWith(SESSION_PREFIX)) sessionStorage.removeItem(key)
  }
}

/** Called when the API rejects the current token (expired, revoked, or the account was deactivated). */
export function onSessionEnded(listener: EndedListener): () => void {
  endedListeners.add(listener)
  return () => { endedListeners.delete(listener) }
}

export function endSession(rejectedToken: string): void {
  // A late 401 of an earlier sign-in must not end the current one.
  if (getAccessToken() !== rejectedToken) return
  clearSession()
  for (const listener of endedListeners) listener()
}
