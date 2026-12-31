import { useRef, useState } from 'react'
import {
  Eraser,
  LoaderCircle,
  Menu,
  RotateCw,
} from 'lucide-react'

import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import AssistantChat from '../components/AssistantChat'
import ConfirmClearModal from '../components/ConfirmClearModal'
import ConversationSidebar from '../components/ConversationSidebar'
import { useAssistant } from '../context/assistantStore'

export default function AiAssistantPage() {
  const { language, text } = useLanguage()
  const [clearModalOpen, setClearModalOpen] = useState(false)
  const [historyExpanded, setHistoryExpanded] = useState(true)
  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const {
    canAccess,
    conversations,
    activeConversation,
    loading,
    loadError,
    sending,
    retryLoad,
    selectConversation,
    startNewConversation,
    clearActiveConversation,
    deleteConversation,
  } = useAssistant()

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

            <AssistantChat inputRef={inputRef} />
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
