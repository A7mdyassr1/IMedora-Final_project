import { useEffect, useRef, type FormEvent, type RefObject } from 'react'
import { Info, LoaderCircle, Monitor, RotateCw, Send, X } from 'lucide-react'

import { useLanguage } from '../../../locales/languageStore'
import { useAssistant } from '../context/assistantStore'
import ChatMessageBubble from './ChatMessageBubble'
import SuggestedQuestionsPanel from './SuggestedQuestionsPanel'

interface Props {
  inputRef: RefObject<HTMLInputElement | null>
  /** In the floating panel: one column, whatever the width of the screen. */
  compact?: boolean
}

/** Messages, loading and error state, and the question field - on the assistant page and in the floating panel. */
export default function AssistantChat({ inputRef, compact = false }: Props) {
  const { text } = useLanguage()
  const messagePaneRef = useRef<HTMLDivElement>(null)
  const {
    suggestedQuestions, activeConversation, sending, sendError, lastFailedPrompt, sendMessage, retryLastPrompt,
    device, setDevice, draft, setDraft,
  } = useAssistant()
  const messages = activeConversation?.messages ?? []

  useEffect(() => {
    const pane = messagePaneRef.current
    if (pane) pane.scrollTo({ top: pane.scrollHeight, behavior: 'smooth' })
  }, [messages.length, sending])

  async function ask(question: string) {
    if (sending || !question.trim()) return
    setDraft('')
    await sendMessage(question.trim())
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    return ask(draft)
  }

  return (
    <>
      <div
        ref={messagePaneRef}
        className={`flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto overscroll-contain px-3 pb-5 pt-2 ${compact ? '' : 'sm:px-6'}`}
      >
        {messages.length === 0 ? (
          <SuggestedQuestionsPanel
            compact={compact}
            questions={suggestedQuestions}
            disabled={sending}
            onSelect={(questionText) => void ask(questionText)}
          />
        ) : (
          messages.map((message) => (
            <ChatMessageBubble key={message.id} message={message} disabled={sending} onFollowUp={(question) => void ask(question)} />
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

      <div className={`w-full shrink-0 px-3 pb-2 ${compact ? '' : 'sm:px-5'}`}>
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
        {device && (
          <p className="mx-auto mb-2 flex w-fit max-w-full items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 py-1 pe-1 ps-3 text-xs font-semibold text-[#0e7560]">
            <Monitor size={14} className="shrink-0" aria-hidden="true" />
            <span className="truncate"><span className="sr-only">{text('السؤال عن الجهاز:', 'Asking about the device:')} </span><bdi>{device.name}</bdi></span>
            <button type="button" onClick={() => { setDevice(null); inputRef.current?.focus() }} disabled={sending} aria-label={text('إزالة الجهاز من السؤال', 'Remove the device from the question')} className="grid h-6 w-6 shrink-0 place-items-center rounded-full hover:bg-teal-100 disabled:opacity-70">
              <X size={14} aria-hidden="true" />
            </button>
          </p>
        )}
        <form
          onSubmit={(event) => void handleSubmit(event)}
          className="mx-auto flex w-full max-w-3xl items-end gap-2 rounded-3xl border border-slate-200 bg-white p-2 shadow-[0_4px_24px_rgba(15,23,42,0.10)]"
        >
          <input
            type="text"
            maxLength={1000}
            ref={inputRef}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            disabled={sending}
            placeholder={text('اكتب سؤالك...', 'Message IMedora...')}
            aria-label={text('اكتب سؤالك للمساعد', 'Type your question for the assistant')}
            className="h-11 min-w-0 flex-1 rounded-2xl bg-transparent px-3 text-sm text-slate-800 outline-none placeholder:text-slate-400 focus:ring-0 disabled:opacity-70"
          />
          <button
            type="submit"
            disabled={sending || !draft.trim()}
            aria-label={text('إرسال السؤال', 'Send question')}
            className="inline-flex h-10 items-center gap-2 rounded-full bg-[#117d64] px-3.5 text-xs font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70"
          >
            <Send size={16} aria-hidden="true" />
            <span className={compact ? 'hidden' : 'hidden sm:inline'}>{text('إرسال', 'Send')}</span>
          </button>
        </form>
      </div>
    </>
  )
}
