import type { AssistantConversation } from '../types/aiAssistant.types'

/**
 * The backend keeps no chat history. Conversations stay in this browser tab only: the `imedora.session.`
 * prefix makes sign-out remove them (see services/session.ts).
 */
const storageKey = (userId: string) => `imedora.session.ai-conversations.${userId}`

export function loadConversations(userId: string): AssistantConversation[] {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(storageKey(userId)) ?? '[]')
    return Array.isArray(parsed) ? parsed as AssistantConversation[] : []
  } catch {
    return []
  }
}

export function saveConversations(userId: string, items: AssistantConversation[]): void {
  try {
    sessionStorage.setItem(storageKey(userId), JSON.stringify(items))
  } catch {
    // Storage full or blocked: the chat still works, it is just not kept after a reload.
  }
}
