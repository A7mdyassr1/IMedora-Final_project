import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  Eraser,
  Info,
  LoaderCircle,
  Menu,
  RotateCw,
  Send,
} from 'lucide-react'

import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import ChatMessageBubble from '../components/ChatMessageBubble'
import ConfirmClearModal from '../components/ConfirmClearModal'
import ConversationSidebar from '../components/ConversationSidebar'
import SuggestedQuestionsPanel from '../components/SuggestedQuestionsPanel'
import { useAiAssistant } from '../hooks/useAiAssistant'
import { useReportThinking } from '../services/assistantThinking'

export default function AiAssistantPage() {
  const { language, text } = useLanguage()
  const location = useLocation()
  const navigate = useNavigate()
  const [input, setInput] = useState('')
  const [clearModalOpen, setClearModalOpen] = useState(false)
  const [historyExpanded, setHistoryExpanded] = useState(true)
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false)
  const messagePaneRef = useRef<HTMLDivElement>(null)
  const handledPromptRef = useRef<string | null>(null)

  const {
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
  } = useAiAssistant()
  useReportThinking(sending)

  const initialPrompt = (location.state as { initialPrompt?: string } | null)?.initialPrompt ?? ''

  useEffect(() => {
    if (!initialPrompt || !canAccess || loading || !activeConversation) return
    if (handledPromptRef.current === initialPrompt) return
    handledPromptRef.current = initialPrompt
    navigate(location.pathname, { replace: true, state: null })
    void sendMessage(initialPrompt)
  }, [initialPrompt, canAccess, loading, activeConversation, location.pathname, navigate, sendMessage])

  useEffect(() => {
    const pane = messagePaneRef.current
    if (pane) pane.scrollTo({ top: pane.scrollHeight, behavior: 'smooth' })
  }, [activeConversation?.messages.length, sending])

  const dir = getLanguageDirection(language)

  if (!canAccess) {
    return (
      <main
        dir={dir}
        className="mx-auto max-w-[1600px] rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900"
      >
        {text(
          'المساعد الذكي متاح لمسؤول النظام ومهندسي وفنيي الأجهزة الطبية فقط.',
          'The AI Assistant is available only to system administrators, biomedical engineers, and technicians.',
        )}
      </main>
    )
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = input.trim()
    if (!trimmed || sending) return
    setInput('')
    await sendMessage(trimmed)
  }

  async function handleSelectSuggestion(questionText: string) {
    if (sending) return
    setInput('')
    await sendMessage(questionText)
  }

  async function handleConfirmClear() {
    await clearActiveConversation()
    setClearModalOpen(false)
  }

  function handleSelectConversation(conversationId: string) {
    selectConversation(conversationId)
    setMobileHistoryOpen(false)
  }

  function handleCreateConversation() {
    void startNewConversation()
    setMobileHistoryOpen(false)
  }

  const messages = activeConversation?.messages ?? []
  const activeTitle = activeConversation?.title
    ? (language === 'en' && activeConversation.title === 'محادثة جديدة'
        ? 'New conversation'
        : language === 'ar' && activeConversation.title === 'New conversation'
          ? 'محادثة جديدة'
          : activeConversation.title)
    : text('محادثة جديدة', 'New conversation')

  return (
    <main
      dir={dir}
      className="flex h-full min-h-0 w-full flex-col overflow-hidden text-slate-800"
    >
      {loading ? (
        <div
          role="status"
          aria-live="polite"
          className="flex min-h-0 flex-1 flex-col items-center justify-center bg-white text-center"
        >
          <LoaderCircle size={24} className="mb-3 animate-spin text-[#0e7560]" aria-hidden="true" />
          <span className="text-sm font-semibold text-slate-600">{text('جارٍ تحميل سجل المحادثات...', 'Loading conversation history...')}</span>
        </div>
      ) : loadError ? (
        <section
          role="alert"
          className="flex min-h-0 flex-1 flex-col items-center justify-center rounded-2xl bg-rose-50/70 px-5 text-center"
        >
          <p className="text-sm font-semibold text-rose-800">{loadError}</p>
          <button
            type="button"
            onClick={retryLoad}
            className="mt-4 inline-flex h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-semibold text-white hover:bg-[#0e7560]"
          >
            <RotateCw size={16} aria-hidden="true" />
            <span>{text('إعادة المحاولة', 'Retry')}</span>
          </button>
        </section>
      ) : (
        <div
          className={`grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,1fr)] gap-3 transition-[grid-template-columns] duration-300 ease-in-out lg:grid-rows-1 ${
            historyExpanded
              ? 'lg:grid-cols-[240px_minmax(0,1fr)]'
              : 'lg:grid-cols-[44px_minmax(0,1fr)]'
          }`}
        >
          <ConversationSidebar
            conversations={conversations}
            activeId={activeConversation?.id ?? null}
            expanded={historyExpanded}
            mobileOpen={mobileHistoryOpen}
            disabled={sending}
            onSelect={handleSelectConversation}
            onCreate={handleCreateConversation}
            onDelete={(id) => void deleteConversation(id)}
            onToggle={() => setHistoryExpanded((expanded) => !expanded)}
            onCloseMobile={() => setMobileHistoryOpen(false)}
          />

          <section
            aria-label={text('نافذة المحادثة', 'Chat window')}
            className="flex min-h-0 flex-col overflow-hidden bg-white"
          >
            <header className="flex items-center justify-between gap-3 px-3 py-2 sm:px-5">
              <div className="flex min-w-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => setMobileHistoryOpen(true)}
                  title={text('فتح سجل المحادثات', 'Open conversation history')}
                  aria-label={text('فتح سجل المحادثات', 'Open conversation history')}
                  className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-slate-100 hover:text-[#0e7560] lg:hidden"
                >
                  <Menu size={18} aria-hidden="true" />
                </button>
                <h2 className="min-w-0 truncate text-xs font-semibold text-slate-500">
                  {activeTitle}
                </h2>
              </div>
              <button
                type="button"
                disabled={sending || messages.length === 0}
                onClick={() => setClearModalOpen(true)}
                className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 disabled:cursor-not-allowed disabled:opacity-70"
              >
                <Eraser size={14} aria-hidden="true" />
                <span>{text('مسح المحادثة', 'Clear chat')}</span>
              </button>
            </header>

            <div
              ref={messagePaneRef}
              className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto overscroll-contain px-3 pb-5 pt-2 sm:px-6"
            >
              {messages.length === 0 ? (
                <SuggestedQuestionsPanel
                  questions={suggestedQuestions}
                  disabled={sending}
                  onSelect={(questionText) => void handleSelectSuggestion(questionText)}
                />
              ) : (
                messages.map((message) => (
                  <ChatMessageBubble key={message.id} message={message} disabled={sending} onFollowUp={(question) => void handleSelectSuggestion(question)} />
                ))
              )}

              {sending && (
                <div
                  role="status"
                  aria-live="polite"
                  className="flex items-center gap-2 px-2 py-2 text-xs font-semibold text-slate-600"
                >
                  <LoaderCircle size={16} className="animate-spin text-[#0e7560]" aria-hidden="true" />
                  <span>{text('جارٍ إعداد الإجابة والتحقق منها، وقد يستغرق ذلك نصف دقيقة...', 'Preparing and checking the answer; this can take half a minute...')}</span>
                </div>
              )}

              {sendError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-rose-50 px-4 py-3 text-xs text-rose-800"
                >
                  <span>{sendError}</span>
                  {lastFailedPrompt && (
                    <button
                      type="button"
                      onClick={() => void retryLastPrompt()}
                      className="inline-flex items-center gap-1 rounded-lg bg-rose-700 px-3 py-1.5 font-bold text-white hover:bg-rose-800"
                    >
                      <RotateCw size={14} aria-hidden="true" />
                      <span>{text('إعادة المحاولة', 'Retry')}</span>
                    </button>
                  )}
                </div>
              )}

            </div>

            <div className="w-full shrink-0 px-3 pb-2 sm:px-5">
              <p
                role="note"
                className="mx-auto mb-2 flex max-w-3xl items-center justify-center gap-1.5 text-center text-[11px] leading-4 text-slate-400"
              >
                <Info size={14} className="shrink-0 text-[#0e7560]" aria-hidden="true" />
                <span>
                  {text(
                    'قد تحتوي إجابات الذكاء الاصطناعي على أخطاء. راجعها قبل التصرف، وهي ليست نصيحة طبية.',
                    'AI answers can contain mistakes. Check them before acting; they are not medical advice.',
                  )}
                </span>
              </p>
              <form
                onSubmit={(event) => void handleSubmit(event)}
                className="mx-auto flex w-full max-w-3xl items-end gap-2 rounded-3xl border border-slate-200 bg-white p-2 shadow-[0_4px_24px_rgba(15,23,42,0.10)]"
              >
                <input
                  type="text"
                  maxLength={1000}
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  disabled={sending}
                  placeholder={text('اكتب سؤالك...', 'Message IMedora...')}
                  aria-label={text('اكتب سؤالك للمساعد', 'Type your question for the assistant')}
                  className="h-11 min-w-0 flex-1 rounded-2xl bg-transparent px-3 text-sm text-slate-800 outline-none placeholder:text-slate-400 focus:ring-0 disabled:opacity-70"
                />
                <button
                  type="submit"
                  disabled={sending || !input.trim()}
                  aria-label={text('إرسال السؤال', 'Send question')}
                  className="inline-flex h-10 items-center gap-2 rounded-full bg-[#117d64] px-3.5 text-xs font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70"
                >
                  <Send size={16} aria-hidden="true" />
                  <span className="hidden sm:inline">{text('إرسال', 'Send')}</span>
                </button>
              </form>
            </div>
          </section>
        </div>
      )}

      <ConfirmClearModal
        open={clearModalOpen}
        busy={sending}
        onCancel={() => setClearModalOpen(false)}
        onConfirm={() => void handleConfirmClear()}
      />
    </main>
  )
}
