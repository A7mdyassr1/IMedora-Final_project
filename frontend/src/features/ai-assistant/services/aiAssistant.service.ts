import type { UserRole } from '../../../types/auth.types'
import type { Language } from '../../../locales/translations'
import { ApiError, apiSend } from '../../../services/apiClient'
import { getAccessToken } from '../../../services/session'
import { canReadMaintenance } from '../../../utils/maintenancePermissions'
import type {
  AiAssistantService, AssistantAnswerType, AssistantConversation, AssistantMessage, AssistantReference, AssistantSource,
  AssistantVerificationOutcome,
} from '../types/aiAssistant.types'
import { loadConversations, saveConversations } from './aiAssistantPersistence'

/** Backend defaults: at most 20 earlier messages of 4,000 characters. */
const MAX_HISTORY_MESSAGES = 20
const MAX_HISTORY_CHARS = 4000
const TITLE_CHARS = 60

interface ChatResponse {
  text: string
  follow_ups: string[]
  source_type: AssistantSource
  data_available: boolean
  verification?: { outcome: AssistantVerificationOutcome; checked: boolean; reason_code?: string | null }
  answer_type?: AssistantAnswerType
  references?: AssistantReference[]
  details?: string[]
}

export function canUseAiAssistant(role: UserRole | undefined): boolean {
  return Boolean(role && canReadMaintenance(role))
}

const newTitle = (language: Language = 'ar') => language === 'en' ? 'New conversation' : 'محادثة جديدة'
const now = () => new Date().toISOString()

function newConversation(language?: Language, title?: string): AssistantConversation {
  const at = now()
  return { id: crypto.randomUUID(), title: title ?? newTitle(language), created_at: at, updated_at: at, messages: [] }
}

/** The assistant works but was given no access to hospital records: asking again gives the same answer. */
export function isDataAccessDisabled(reason: unknown): boolean {
  const cause = reason instanceof Error && !(reason instanceof ApiError) ? reason.cause : reason
  return cause instanceof ApiError && cause.code === 'ai_data_access_disabled'
}

function describeFailure(reason: unknown, language: Language): string {
  const en = language === 'en'
  if (reason instanceof ApiError) {
    if (reason.status === 0) return en ? 'The server could not be reached. Check your connection and try again.' : 'تعذر الوصول إلى الخادم. تحقق من الاتصال ثم أعد المحاولة.'
    if (isDataAccessDisabled(reason)) return en ? 'The assistant has no access to live hospital records, so it cannot answer this. It can still help with general questions and manuals.' : 'لا يملك المساعد صلاحية الوصول إلى سجلات المستشفى المباشرة، لذلك لا يمكنه الإجابة عن هذا السؤال. ما زال بإمكانه المساعدة في الأسئلة العامة وأدلة الاستخدام.'
    if (reason.status === 503) return en ? 'The AI assistant is not available right now. Please try again later.' : 'المساعد الذكي غير متاح الآن. يرجى المحاولة لاحقًا.'
    if (reason.status === 502) return en ? 'The AI assistant could not answer this time. Please try again.' : 'لم يتمكن المساعد الذكي من الإجابة هذه المرة. يرجى إعادة المحاولة.'
  }
  return en ? 'Could not process your question right now. Please try again.' : 'تعذر معالجة سؤالك حاليًا. يرجى المحاولة مرة أخرى.'
}

export const aiAssistantService: AiAssistantService = {
  getSuggestedQuestions(_caller, language = 'ar') {
    // General and manual questions only: live hospital-record access is switched off on the server.
    return language === 'en'
      ? [
          { id: 'clean', category: 'Manuals', text: 'According to the manual, how should an anesthesia machine be cleaned?' },
          { id: 'preventive', category: 'Maintenance', text: 'What is the difference between preventive and corrective maintenance?' },
          { id: 'calibration', category: 'Quality', text: 'Why do medical devices need regular calibration?' },
          { id: 'battery', category: 'Devices', text: 'What are common causes of a patient monitor battery alarm?' },
        ]
      : [
          { id: 'clean', category: 'الأدلة', text: 'حسب دليل الاستخدام، كيف يتم تنظيف جهاز التخدير؟' },
          { id: 'preventive', category: 'الصيانة', text: 'ما الفرق بين الصيانة الوقائية والصيانة التصحيحية؟' },
          { id: 'calibration', category: 'الجودة', text: 'لماذا تحتاج الأجهزة الطبية إلى معايرة دورية؟' },
          { id: 'battery', category: 'الأجهزة', text: 'ما الأسباب الشائعة لإنذار بطارية جهاز مراقبة المريض؟' },
        ]
  },

  async listConversations(caller) {
    return loadConversations(caller.user_id)
  },

  async createConversation(caller, title, language) {
    const created = newConversation(language, title)
    saveConversations(caller.user_id, [created, ...loadConversations(caller.user_id)])
    return created
  },

  async sendMessage(conversationId, question, caller, language = 'ar', deviceId) {
    const conversation = loadConversations(caller.user_id).find((item) => item.id === conversationId) ?? newConversation(language)
    const askedAt = now()
    const token = getAccessToken()
    let response: ChatResponse
    try {
      response = await apiSend<ChatResponse>('POST', '/ai/chat', {
        question,
        structured_notice: true, // this app shows the one notice itself (answerNotice.ts)
        ...(deviceId ? { device_id: deviceId } : {}),
        history: conversation.messages.slice(-MAX_HISTORY_MESSAGES)
          .map((message) => ({ role: message.role, text: message.content.slice(0, MAX_HISTORY_CHARS) })),
      })
    } catch (reason) {
      throw new Error(describeFailure(reason, language), { cause: reason })
    }
    if (getAccessToken() !== token) throw new Error('signed out') // nothing of an ended session is stored again
    const reply: AssistantMessage = {
      id: crypto.randomUUID(),
      role: 'assistant',
      content: response.text,
      created_at: now(),
      info: {
        source: response.source_type,
        data_available: response.data_available,
        // No status is never a verified answer.
        outcome: response.verification?.outcome ?? 'REVIEW_REQUIRED',
        checked: response.verification?.checked ?? false,
        reason_code: response.verification?.reason_code ?? null,
        answer_type: response.answer_type,
        references: response.references ?? [],
        details: response.details ?? [],
        follow_ups: response.follow_ups,
      },
    }
    const updated: AssistantConversation = {
      ...conversation,
      title: conversation.messages.length ? conversation.title : question.slice(0, TITLE_CHARS),
      updated_at: reply.created_at,
      messages: [...conversation.messages, { id: crypto.randomUUID(), role: 'user', content: question, created_at: askedAt }, reply],
    }
    saveConversations(caller.user_id, [updated, ...loadConversations(caller.user_id).filter((item) => item.id !== updated.id)])
    return { conversation: updated, reply }
  },

  async clearConversation(conversationId, caller, language) {
    const items = loadConversations(caller.user_id)
    const current = items.find((item) => item.id === conversationId) ?? newConversation(language)
    const cleared = { ...current, title: newTitle(language), messages: [], updated_at: now() }
    saveConversations(caller.user_id, items.map((item) => item.id === conversationId ? cleared : item))
    return cleared
  },

  async deleteConversation(conversationId, caller) {
    saveConversations(caller.user_id, loadConversations(caller.user_id).filter((item) => item.id !== conversationId))
  },
}
export type { AssistantCallerContext, AssistantConversation } from '../types/aiAssistant.types'
