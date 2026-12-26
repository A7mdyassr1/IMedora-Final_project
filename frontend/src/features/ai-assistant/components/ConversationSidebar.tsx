import { ChevronLeft, ChevronRight, Menu, MessageSquare, Plus, Trash2, X } from 'lucide-react'
import { useEffect } from 'react'

import type { AssistantConversation } from '../types/aiAssistant.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageLocale } from '../../../locales/direction.utils'

interface ConversationSidebarProps {
  conversations: AssistantConversation[]
  activeId: string | null
  expanded: boolean
  mobileOpen: boolean
  disabled?: boolean
  onSelect: (id: string) => void
  onCreate: () => void
  onDelete: (id: string) => void
  onToggle: () => void
  onCloseMobile: () => void
}

function formatDate(iso: string, locale: string): string {
  const date = new Date(iso)
  if (!Number.isFinite(date.getTime())) return ''
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
  }).format(date)
}

export default function ConversationSidebar({
  conversations,
  activeId,
  expanded,
  mobileOpen,
  disabled = false,
  onSelect,
  onCreate,
  onDelete,
  onToggle,
  onCloseMobile,
}: ConversationSidebarProps) {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const ToggleIcon = language === 'ar'
    ? (expanded ? ChevronRight : ChevronLeft)
    : (expanded ? ChevronLeft : ChevronRight)

  useEffect(() => {
    if (!mobileOpen) return
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') onCloseMobile()
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [mobileOpen, onCloseMobile])

  function displayTitle(title: string) {
    if (language === 'en' && title === 'محادثة جديدة') return 'New conversation'
    if (language === 'ar' && title === 'New conversation') return 'محادثة جديدة'
    return title
  }

  function renderConversationList() {
    return (
      <ul className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto overscroll-contain">
        {conversations.map((conv) => {
          const isActive = conv.id === activeId
          const resolvedTitle = displayTitle(conv.title)
          return (
            <li
              key={conv.id}
              className={`group flex shrink-0 items-center gap-1 rounded-xl px-2.5 py-2 transition ${
                isActive
                  ? 'bg-white text-[#173b50] shadow-sm'
                  : 'text-slate-600 hover:bg-white'
              }`}
            >
              <button
                type="button"
                disabled={disabled}
                onClick={() => onSelect(conv.id)}
                className="flex min-w-0 flex-1 items-center gap-2 text-start"
              >
                <MessageSquare
                  size={16}
                  aria-hidden="true"
                  className={`shrink-0 ${isActive ? 'text-[#0e7560]' : 'text-slate-400'}`}
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium">{resolvedTitle}</p>
                  <p className="mt-0.5 truncate text-[11px] text-slate-400">
                    {text(`${conv.messages.length} رسالة`, `${conv.messages.length} message(s)`)} · {formatDate(conv.updated_at, locale)}
                  </p>
                </div>
              </button>

              <button
                type="button"
                disabled={disabled}
                onClick={() => onDelete(conv.id)}
                aria-label={text(`حذف المحادثة ${resolvedTitle}`, `Delete conversation ${resolvedTitle}`)}
                className="grid h-7 w-7 shrink-0 place-items-center rounded-lg text-slate-400 transition hover:bg-rose-50 hover:text-rose-700 disabled:opacity-70"
              >
                <Trash2 size={14} aria-hidden="true" />
              </button>
            </li>
          )
        })}
      </ul>
    )
  }

  return (
    <>
      <aside
        aria-label={text('سجل المحادثات', 'Conversation history')}
        className={`hidden min-h-0 flex-col overflow-hidden rounded-2xl bg-slate-50 p-2.5 transition-[width] duration-300 ease-in-out lg:flex ${
          expanded ? 'w-[240px]' : 'w-11 items-center'
        }`}
      >
        {expanded ? (
          <>
            <div className="mb-2 flex items-center justify-between gap-1">
              <button
                type="button"
                onClick={onToggle}
                title={text('طي سجل المحادثات', 'Collapse conversation history')}
                aria-label={text('طي سجل المحادثات', 'Collapse conversation history')}
                className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-white hover:text-[#0e7560]"
              >
                <ToggleIcon size={18} aria-hidden="true" />
              </button>
              <h2 className="min-w-0 flex-1 truncate text-xs font-bold text-slate-600">
                {text('المحادثات', 'Conversations')}
              </h2>
              <button
                type="button"
                disabled={disabled}
                onClick={onCreate}
                title={text('محادثة جديدة', 'New chat')}
                aria-label={text('محادثة جديدة', 'New chat')}
                className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg px-2 text-xs font-semibold text-[#0e7560] transition hover:bg-white disabled:opacity-70"
              >
                <Plus size={16} aria-hidden="true" />
                <span>{text('جديد', 'New')}</span>
              </button>
            </div>
            {renderConversationList()}
          </>
        ) : (
          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={onToggle}
              title={text('فتح سجل المحادثات', 'Expand conversation history')}
              aria-label={text('فتح سجل المحادثات', 'Expand conversation history')}
              className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 transition hover:bg-white hover:text-[#0e7560]"
            >
              <Menu size={18} aria-hidden="true" />
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={onCreate}
              title={text('محادثة جديدة', 'New chat')}
              aria-label={text('محادثة جديدة', 'New chat')}
              className="grid h-8 w-8 place-items-center rounded-lg bg-[#117d64] text-white transition hover:bg-[#0e7560] disabled:opacity-70"
            >
              <Plus size={18} aria-hidden="true" />
            </button>
          </div>
        )}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            aria-label={text('إغلاق سجل المحادثات', 'Close conversation history')}
            onClick={onCloseMobile}
            className="absolute inset-0 h-full w-full bg-slate-950/35"
          />
          <aside
            aria-label={text('سجل المحادثات', 'Conversation history')}
            className="absolute inset-y-0 start-0 flex w-[min(280px,85vw)] flex-col overflow-hidden bg-slate-50 p-3 shadow-2xl"
          >
            <div className="mb-3 flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-700">{text('المحادثات', 'Conversations')}</h2>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={disabled}
                  onClick={onCreate}
                  title={text('محادثة جديدة', 'New chat')}
                  aria-label={text('محادثة جديدة', 'New chat')}
                  className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-xs font-semibold text-[#0e7560] transition hover:bg-white disabled:opacity-70"
                >
                  <Plus size={16} aria-hidden="true" />
                  <span>{text('محادثة جديدة', 'New chat')}</span>
                </button>
                <button
                  type="button"
                  onClick={onCloseMobile}
                  title={text('إغلاق سجل المحادثات', 'Close conversation history')}
                  aria-label={text('إغلاق سجل المحادثات', 'Close conversation history')}
                  className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 hover:bg-white"
                >
                  <X size={18} aria-hidden="true" />
                </button>
              </div>
            </div>
            {renderConversationList()}
          </aside>
        </div>
      )}
    </>
  )
}
