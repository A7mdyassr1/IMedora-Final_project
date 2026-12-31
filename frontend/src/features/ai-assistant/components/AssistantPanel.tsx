import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { LoaderCircle, Plus, RotateCw, X } from 'lucide-react'

import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useAssistant } from '../context/assistantStore'
import AssistantChat from './AssistantChat'
import AssistantRobotIcon from './AssistantRobotIcon'
import './AssistantPanel.css'

/**
 * The floating button and its chat, on top of the current page: opening, asking and closing never change the page. It is
 * mounted once in the layout, so it stays as it is while the user moves between pages. The assistant page has the same
 * conversation, so the button is not shown there.
 */
export default function AssistantPanel() {
  const { language, text } = useLanguage()
  const { pathname } = useLocation()
  const { canAccess, activeConversation, loading, loadError, sending, retryLoad, startNewConversation } = useAssistant()
  const [open, setOpen] = useState(false)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const hidden = !canAccess || pathname === '/ai-assistant'
  const visible = open && !hidden

  const close = useCallback(() => {
    setOpen(false)
    // On phones the button is hidden behind the open sheet: focus it once it is back.
    requestAnimationFrame(() => triggerRef.current?.focus())
  }, [])

  useEffect(() => {
    if (!visible) return
    inputRef.current?.focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      if (document.querySelector('[role="dialog"][aria-modal="true"]')) return // Escape belongs to that dialog
      close()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [visible, close])

  if (hidden) return null

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`ai-assistant-trigger ${visible ? 'is-open' : ''}`}
        onClick={() => (visible ? close() : setOpen(true))}
        aria-label={visible ? text('إغلاق المساعد الذكي', 'Close the smart assistant') : text('افتح المساعد الذكي', 'Open the smart assistant')}
        aria-expanded={visible}
      >
        {visible ? <X size={24} aria-hidden="true" /> : <AssistantRobotIcon thinking={sending} />}
      </button>

      {visible && (
        <section
          className="ai-assistant-panel"
          role="dialog"
          aria-modal="false"
          aria-label={text('المساعد الذكي', 'Smart assistant')}
          dir={getLanguageDirection(language)}
        >
          <header className="ai-assistant-header">
            <span className="ai-assistant-avatar"><AssistantRobotIcon className="h-7 w-7" thinking={sending} /></span>
            <h2>{text('مساعد IMedora', 'IMedora assistant')}</h2>
            <button
              type="button"
              onClick={() => { void startNewConversation(); inputRef.current?.focus() }}
              disabled={sending || loading || !activeConversation?.messages.length}
              aria-label={text('محادثة جديدة', 'New chat')}
              title={text('محادثة جديدة', 'New chat')}
            >
              <Plus size={20} aria-hidden="true" />
            </button>
            <button type="button" onClick={close} aria-label={text('إغلاق', 'Close')} title={text('إغلاق', 'Close')}>
              <X size={20} aria-hidden="true" />
            </button>
          </header>

          {loading ? (
            <p role="status" className="ai-assistant-state">
              <LoaderCircle size={20} className="animate-spin" aria-hidden="true" />
              {text('جارٍ تحميل سجل المحادثات...', 'Loading conversation history...')}
            </p>
          ) : loadError ? (
            <div role="alert" className="ai-assistant-state">
              <p>{loadError}</p>
              <button type="button" onClick={retryLoad} className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-semibold text-white hover:bg-[#0e7560]">
                <RotateCw size={16} aria-hidden="true" />{text('إعادة المحاولة', 'Retry')}
              </button>
            </div>
          ) : <AssistantChat inputRef={inputRef} compact />}
        </section>
      )}
    </>
  )
}
