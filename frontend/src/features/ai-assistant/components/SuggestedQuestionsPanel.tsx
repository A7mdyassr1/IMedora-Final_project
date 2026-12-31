import { HelpCircle, MessageSquareText } from 'lucide-react'

import type { SuggestedQuestion } from '../types/aiAssistant.types'
import { useLanguage } from '../../../locales/languageStore'

interface SuggestedQuestionsPanelProps {
  questions: SuggestedQuestion[]
  disabled?: boolean
  compact?: boolean
  onSelect: (questionText: string) => void
}

export default function SuggestedQuestionsPanel({
  questions,
  disabled = false,
  compact = false,
  onSelect,
}: SuggestedQuestionsPanelProps) {
  const { text } = useLanguage()

  return (
    <section
      aria-label={text('الأسئلة المقترحة', 'Suggested questions')}
      className="mx-auto flex min-h-full w-full max-w-3xl flex-col items-center justify-center py-5 text-center sm:py-8"
    >
      <span className="mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-[#117d64] text-white">
        <MessageSquareText size={24} aria-hidden="true" />
      </span>

      <h2 className="text-xl font-bold tracking-tight text-[#173b50] sm:text-2xl">
        {text('مرحبًا بك في مساعد IMedora', 'Welcome to the IMedora assistant')}
      </h2>
      <p className="mt-2 max-w-xl text-sm leading-6 text-slate-500">
        {text(
          'اسأل عن الأجهزة الطبية وصيانتها أو عن الأدلة المرجعية. يمكن للمساعد أيضًا الإجابة من سجلات المستشفى التي يحق لحسابك الاطلاع عليها، عندما يكون هذا الوصول مفعّلًا.',
          'Ask about medical devices and their maintenance, or about the reference manuals. The assistant can also answer from the hospital records your account may read, when that access is switched on.',
        )}
      </p>

      <div className={`grid w-full grid-cols-1 gap-2 text-start ${compact ? 'mt-4' : 'mt-7 sm:grid-cols-2'}`}>
        {questions.map((item) => (
          <button
            key={item.id}
            type="button"
            disabled={disabled}
            onClick={() => onSelect(item.text)}
            className="flex min-h-16 items-center gap-3 rounded-2xl bg-slate-50 px-4 py-3 text-start transition hover:bg-teal-50 disabled:cursor-not-allowed disabled:opacity-70"
          >
            <HelpCircle size={18} className="shrink-0 text-[#0e7560]" aria-hidden="true" />
            <div className="min-w-0">
              <span className="block text-[11px] font-semibold text-slate-400">{item.category}</span>
              <span className="mt-0.5 block text-xs font-semibold leading-5 text-[#173b50]">
                {item.text}
              </span>
            </div>
          </button>
        ))}
      </div>
    </section>
  )
}
