import type { UserRole } from '../../../types/auth.types'
import type { Language } from '../../../locales/translations'

export type AssistantMessageRole = 'user' | 'assistant'
export type AssistantSource = 'structured_data' | 'general_knowledge' | 'rag_document' | 'mixed' | 'unavailable'
/** Result of the automatic answer check (QVL). BLOCK: `text` is the server's fixed "withheld" answer. */
export type AssistantVerificationOutcome = 'PASS' | 'REVIEW_REQUIRED' | 'BLOCK'

/** Which notice an answer gets. */
export type AssistantAnswerType = 'hospital_records' | 'documents' | 'general_knowledge'

/** A source: a record area, a document, or a manual to read beside the answer (`see_also`). */
export interface AssistantReference {
  kind: 'records' | 'document' | 'see_also'
  name: string
  pages: number[]
}

export interface AssistantCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  hospital_name: string
  department_id: string | null
  role: UserRole
}

/** What the backend says about an answer; shown with it, never hidden. Optional fields: answers kept from before them. */
export interface AssistantAnswerInfo {
  source: AssistantSource
  data_available: boolean
  outcome: AssistantVerificationOutcome
  checked: boolean
  follow_ups: string[]
  reason_code?: string | null
  answer_type?: AssistantAnswerType
  references?: AssistantReference[]
  details?: string[]
}

export interface AssistantMessage {
  id: string
  role: AssistantMessageRole
  content: string
  created_at: string
  info?: AssistantAnswerInfo
}

export interface AssistantConversation {
  id: string
  title: string
  created_at: string
  updated_at: string
  messages: AssistantMessage[]
}

export interface SuggestedQuestion {
  id: string
  category: string
  text: string
}

export interface AiAssistantService {
  getSuggestedQuestions(caller: AssistantCallerContext, language?: Language): SuggestedQuestion[]
  listConversations(caller: AssistantCallerContext): Promise<AssistantConversation[]>
  createConversation(caller: AssistantCallerContext, title?: string, language?: Language): Promise<AssistantConversation>
  sendMessage(
    conversationId: string,
    question: string,
    caller: AssistantCallerContext,
    language?: Language,
    deviceId?: string,
  ): Promise<{ conversation: AssistantConversation; reply: AssistantMessage }>
  clearConversation(
    conversationId: string,
    caller: AssistantCallerContext,
    language?: Language,
  ): Promise<AssistantConversation>
  deleteConversation(conversationId: string, caller: AssistantCallerContext): Promise<void>
}
