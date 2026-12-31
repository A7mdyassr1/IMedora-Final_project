import { useCallback, useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import {
  aiAssistantService,
  canUseAiAssistant,
  isDataAccessDisabled,
  type AssistantCallerContext,
  type AssistantConversation,
} from '../services/aiAssistant.service'

const EMPTY_CONVERSATIONS: AssistantConversation[] = []

/** The chat state. Used once, by AssistantProvider; everything else reads it with useAssistant(). */
export function useAiAssistant(deviceId?: string) {
  const { user } = useAuth()
  const { language, text } = useLanguage()

  const caller = useMemo<AssistantCallerContext | null>(
    () =>
      user
        ? {
            user_id: user.id,
            full_name: user.full_name,
            organization_id: user.organization_id,
            hospital_id: user.hospital_id,
            hospital_name: user.hospital_name,
            department_id: user.department_id,
            role: user.role,
          }
        : null,
    [user],
  )

  const canAccess = Boolean(caller && canUseAiAssistant(caller.role))

  const suggestedQuestions = useMemo(
    () => (caller && canAccess ? aiAssistantService.getSuggestedQuestions(caller, language) : []),
    [caller, canAccess, language],
  )

  const [state, setState] = useState<{
    key: string
    conversations: AssistantConversation[]
    activeId: string | null
    error: string | null
  } | null>(null)
  const [reloadTick, setReloadTick] = useState(0)
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [lastFailedPrompt, setLastFailedPrompt] = useState<{ question: string; deviceId?: string } | null>(null)

  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${reloadTick}`
  const loading = Boolean(caller && canAccess) && state?.key !== requestKey
  const conversations = useMemo(
    () => (state?.key === requestKey ? state.conversations : EMPTY_CONVERSATIONS),
    [state, requestKey],
  )
  const loadError = state?.key === requestKey ? state.error : null
  const activeConversation = useMemo(
    () =>
      conversations.find((item) => item.id === state?.activeId) ??
      conversations[0] ??
      null,
    [conversations, state?.activeId],
  )

  const retryLoad = useCallback(() => {
    setReloadTick((tick) => tick + 1)
  }, [])

  useEffect(() => {
    if (!caller || !canAccess) return
    let active = true

    aiAssistantService
      .listConversations(caller)
      .then(async (list) => {
        if (!active) return
        if (list.length === 0) {
          const created = await aiAssistantService.createConversation(caller, undefined, language)
          if (!active) return
          setState({
            key: requestKey,
            conversations: [created],
            activeId: created.id,
            error: null,
          })
          return
        }
        setState((prev) => ({
          key: requestKey,
          conversations: list,
          activeId:
            prev && list.some((item) => item.id === prev.activeId)
              ? prev.activeId
              : list[0].id,
          error: null,
        }))
      })
      .catch(() => {
        if (!active) return
        setState({
          key: requestKey,
          conversations: [],
          activeId: null,
          error: text('تعذر تحميل سجل المحادثات. يرجى المحاولة مرة أخرى.', 'Could not load conversation history. Please try again.'),
        })
      })

    return () => {
      active = false
    }
  }, [caller, canAccess, language, requestKey, text])

  const selectConversation = useCallback((conversationId: string) => {
    setSendError(null)
    setLastFailedPrompt(null)
    setState((prev) => (prev ? { ...prev, activeId: conversationId } : prev))
  }, [])

  const startNewConversation = useCallback(async () => {
    if (!caller || !canAccess || sending) return null
    setSendError(null)
    setLastFailedPrompt(null)
    const created = await aiAssistantService.createConversation(caller, undefined, language)
    setState((prev) => ({
      key: requestKey,
      conversations: [created, ...(prev?.key === requestKey ? prev.conversations : [])],
      activeId: created.id,
      error: null,
    }))
    return created
  }, [caller, canAccess, language, sending, requestKey])

  const sendMessage = useCallback(
    async (question: string, about: string | undefined = deviceId) => {
      if (!caller || !canAccess || sending) return
      const trimmed = question.trim()
      if (!trimmed) return

      setSending(true)
      setSendError(null)
      setLastFailedPrompt(null)

      try {
        let targetId = activeConversation?.id
        if (!targetId) {
          const created = await aiAssistantService.createConversation(caller, undefined, language)
          targetId = created.id
        }

        const { conversation } = await aiAssistantService.sendMessage(targetId, trimmed, caller, language, about)
        setState((prev) => {
          const existing = prev?.key === requestKey ? prev.conversations : []
          const withoutTarget = existing.filter((item) => item.id !== conversation.id)
          return {
            key: requestKey,
            conversations: [conversation, ...withoutTarget],
            activeId: conversation.id,
            error: null,
          }
        })
      } catch (reason) {
        const message =
          reason instanceof Error && reason.message
            ? reason.message
            : text('تعذر معالجة سؤالك حاليًا. يرجى المحاولة مرة أخرى.', 'Could not process your question right now. Please try again.')
        setSendError(message)
        setLastFailedPrompt(isDataAccessDisabled(reason) ? null : { question: trimmed, deviceId: about }) // no Retry button: it cannot help
      } finally {
        setSending(false)
      }
    },
    [caller, canAccess, sending, activeConversation, deviceId, language, requestKey, text],
  )

  const retryLastPrompt = useCallback(async () => {
    if (!lastFailedPrompt) return
    await sendMessage(lastFailedPrompt.question, lastFailedPrompt.deviceId)
  }, [lastFailedPrompt, sendMessage])

  const clearActiveConversation = useCallback(async () => {
    if (!caller || !canAccess || !activeConversation || sending) return
    setSendError(null)
    setLastFailedPrompt(null)
    const cleared = await aiAssistantService.clearConversation(activeConversation.id, caller, language)
    setState((prev) => {
      if (!prev || prev.key !== requestKey) return prev
      return {
        ...prev,
        conversations: prev.conversations.map((item) =>
          item.id === cleared.id ? cleared : item,
        ),
      }
    })
  }, [caller, canAccess, activeConversation, language, sending, requestKey])

  const deleteConversation = useCallback(
    async (conversationId: string) => {
      if (!caller || !canAccess || sending) return
      setSendError(null)
      await aiAssistantService.deleteConversation(conversationId, caller)
      const remaining = conversations.filter((item) => item.id !== conversationId)
      if (remaining.length === 0) {
        const created = await aiAssistantService.createConversation(caller, undefined, language)
        setState({
          key: requestKey,
          conversations: [created],
          activeId: created.id,
          error: null,
        })
        return
      }
      setState((prev) => {
        if (!prev || prev.key !== requestKey) return prev
        const nextActive =
          prev.activeId === conversationId ? remaining[0].id : prev.activeId
        return {
          ...prev,
          conversations: remaining,
          activeId: nextActive,
        }
      })
    },
    [caller, canAccess, sending, conversations, language, requestKey],
  )

  return useMemo(() => ({
    caller,
    canAccess,
    suggestedQuestions,
    conversations,
    activeConversation,
    loading,
    loadError,
    sending,
    sendError,
    lastFailedPrompt,
    retryLoad,
    selectConversation,
    startNewConversation,
    sendMessage,
    retryLastPrompt,
    clearActiveConversation,
    deleteConversation,
  }), [
    caller, canAccess, suggestedQuestions, conversations, activeConversation, loading, loadError, sending, sendError,
    lastFailedPrompt, retryLoad, selectConversation, startNewConversation, sendMessage, retryLastPrompt,
    clearActiveConversation, deleteConversation,
  ])
}
