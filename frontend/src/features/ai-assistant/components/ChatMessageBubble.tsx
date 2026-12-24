import { Bot } from 'lucide-react'

import type { AssistantMessage } from '../types/aiAssistant.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageLocale } from '../../../locales/direction.utils'
import AnswerInfo from './AnswerInfo'

function formatTime(iso: string, locale: string): string {
  const date = new Date(iso)
  if (!Number.isFinite(date.getTime())) return ''
  return new Intl.DateTimeFormat(locale, {
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

interface ChatMessageBubbleProps {
  message: AssistantMessage
  disabled: boolean
  onFollowUp: (question: string) => void
}

export default function ChatMessageBubble({ message, disabled, onFollowUp }: ChatMessageBubbleProps) {
  const { language, text } = useLanguage()
  const isUser = message.role === 'user'

  return (
    <article
      className={`mx-auto flex w-full max-w-3xl items-start gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}
      aria-label={isUser ? text('رسالة المستخدم', 'User message') : text('رد المساعد', 'Assistant reply')}
    >
      {!isUser && (
        <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#149978] text-white">
          <Bot size={17} aria-hidden="true" />
        </span>
      )}
      <div className={`min-w-0 ${isUser ? 'max-w-[88%] sm:max-w-[78%]' : 'flex-1'}`}>
        <div className={`mb-1.5 flex items-center gap-2 text-[11px] ${isUser ? 'justify-end' : ''}`}>
          {!isUser && <span className="font-bold text-[#173b50]">{text('مساعد IMedora', 'IMedora')}</span>}
          <time dateTime={message.created_at} className="text-slate-400">
            {formatTime(message.created_at, getLanguageLocale(language))}
          </time>
        </div>
        {isUser ? (
          <p className="whitespace-pre-wrap break-words rounded-3xl bg-slate-100 px-4 py-3 text-sm leading-6 text-slate-800">
            {message.content}
          </p>
        ) : (
          <>
            <p dir="auto" className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-800">
              {message.content}
            </p>
            {message.info && <AnswerInfo info={message.info} />}
            {message.info && message.info.follow_ups.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {message.info.follow_ups.map((question) => (
                  <button key={question} type="button" dir="auto" disabled={disabled} onClick={() => onFollowUp(question)} className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-start text-xs font-semibold text-[#0e7560] transition hover:bg-teal-50 disabled:opacity-50">{question}</button>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </article>
  )
}
