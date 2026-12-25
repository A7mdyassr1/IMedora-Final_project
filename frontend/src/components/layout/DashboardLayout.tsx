
import { useCallback, useEffect, useRef, useState, type SetStateAction } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { X, Send } from 'lucide-react'

import { useAuth } from '../../features/auth/context/AuthContext'
import AssistantRobotIcon from '../../features/ai-assistant/components/AssistantRobotIcon'
import { canUseAiAssistant } from '../../features/ai-assistant/services/aiAssistant.service'
import { useAssistantThinking } from '../../features/ai-assistant/services/assistantThinking'
import Sidebar from '../Sidebar'
import Header from './Header'
import { useLanguage } from '../../locales/languageStore'

function DashboardLayout() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const canUseAssistant = canUseAiAssistant(user?.role)
  const thinking = useAssistantThinking()
  const [collapsed, setCollapsed] = useState(false)
  const [panelState, setPanelState] = useState({ pathname: '', mobileOpen: false, aiOpen: false })
  const [message, setMessage] = useState('')

  const aiPanelRef = useRef<HTMLDivElement>(null)
  const aiTriggerRef = useRef<HTMLButtonElement>(null)
  const location = useLocation()
  const activePanelState = panelState.pathname === location.pathname
    ? panelState
    : { pathname: location.pathname, mobileOpen: false, aiOpen: false }
  const mobileOpen = activePanelState.mobileOpen
  const aiOpen = activePanelState.aiOpen
  const setPanelValue = useCallback((key: 'mobileOpen' | 'aiOpen', value: SetStateAction<boolean>) => {
    setPanelState((previous) => {
      const current = previous.pathname === location.pathname
        ? previous
        : { pathname: location.pathname, mobileOpen: false, aiOpen: false }
      return { ...current, [key]: typeof value === 'function' ? value(current[key]) : value }
    })
  }, [location.pathname])
  const setMobileOpen = useCallback((value: SetStateAction<boolean>) => setPanelValue('mobileOpen', value), [setPanelValue])
  const setAiOpen = useCallback((value: SetStateAction<boolean>) => setPanelValue('aiOpen', value), [setPanelValue])

  // إغلاق المساعد عند الضغط خارج نافذته
  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      const target = event.target as Node

      if (
        aiPanelRef.current?.contains(target) ||
        aiTriggerRef.current?.contains(target)
      ) {
        return
      }

      setAiOpen(false)
    }

    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setAiOpen(false)
        setMobileOpen(false)
      }
    }

    document.addEventListener('mousedown', handleOutsideClick)
    document.addEventListener('keydown', handleEscape)

    return () => {
      document.removeEventListener('mousedown', handleOutsideClick)
      document.removeEventListener('keydown', handleEscape)
    }
  }, [setAiOpen, setMobileOpen])

  // إغلاق المساعد والقائمة عند الانتقال لصفحة أخرى
  return (
    <div
      className={`dashboard-shell
        ${collapsed ? 'sidebar-collapsed' : ''}
        ${mobileOpen ? 'sidebar-mobile-open' : ''}
      `}
      dir={language === 'ar' ? 'rtl' : 'ltr'}
    >
      <Sidebar
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onToggle={() => setCollapsed((previous) => !previous)}
        onClose={() => setMobileOpen(false)}
      />

      <div className="dashboard-main">
        <Header
          mobileOpen={mobileOpen}
          onMenuClick={() => setMobileOpen((previous) => !previous)}
        />

        <main className="dashboard-content">
          <Outlet />
        </main>
      </div>

      {/* زر فتح المساعد */}
      {canUseAssistant && (
        <button
          ref={aiTriggerRef}
          type="button"
          className={`ai-assistant-trigger ${aiOpen ? 'is-open' : ''}`}
          onClick={() => setAiOpen((previous) => !previous)}
          aria-label={aiOpen ? text('إغلاق مساعد IMedora', 'Close IMedora assistant') : text('افتح المساعد الذكي', 'Open the smart assistant')}
          aria-expanded={aiOpen}
        >
          {aiOpen ? <X size={24} /> : <AssistantRobotIcon thinking={thinking} />}
        </button>
      )}

      {/* نافذة المساعد */}
      {canUseAssistant && aiOpen && (
        <section
          ref={aiPanelRef}
          className="ai-assistant-panel"
          role="dialog"
          aria-modal="false"
          aria-label={text('مساعد IMedora', 'IMedora assistant')}
          dir={language === 'ar' ? 'rtl' : 'ltr'}
        >
          <header className="ai-assistant-header">
            <div className="ai-assistant-identity">
              <span className="ai-assistant-avatar">
                <AssistantRobotIcon className="h-7 w-7" thinking={thinking} />
              </span>

              <div>
                <h2>{text('مساعد IMedora', 'IMedora assistant')}</h2>
                <p>{text('مساعدك في إدارة الأجهزة الطبية', 'Your medical equipment management assistant')}</p>
              </div>
            </div>

            <button
              type="button"
              className="ai-assistant-close"
              onClick={() => setAiOpen(false)}
              aria-label={text('إغلاق المساعد', 'Close assistant')}
            >
              <X size={20} />
            </button>
          </header>

          <div className="ai-assistant-body">
            <div className="ai-welcome">
              <span className="ai-welcome-icon">
                <AssistantRobotIcon className="h-9 w-9" thinking={thinking} />
              </span>

              <h3>{text('أهلاً بك في مساعد IMedora', 'Welcome to the IMedora assistant')}</h3>
              <p>
                {text('اسألني عن الأجهزة الطبية والصيانة وإدارة النظام.', 'Ask me about medical devices, maintenance, and system management.')}
              </p>
            </div>

            <div className="ai-suggestions">
              <p className="ai-suggestions-title">{text('يمكنك البدء بسؤال مثل:', 'Try asking a question such as:')}</p>

              <button
                type="button"
                onClick={() => {
                  setAiOpen(false)
                  navigate('/ai-assistant', { state: { initialPrompt: text('ما الأجهزة التي تحتاج إلى صيانة قريبًا؟', 'Which devices need maintenance soon?') } })
                }}
              >
                {text('ما الأجهزة التي تحتاج إلى صيانة قريبًا؟', 'Which devices need maintenance soon?')}
              </button>

              <button
                type="button"
                onClick={() => {
                  setAiOpen(false)
                  navigate('/ai-assistant', { state: { initialPrompt: text('ما البلاغات التي ما زالت مفتوحة؟', 'Which tickets are still open?') } })
                }}
              >
                {text('ما البلاغات التي ما زالت مفتوحة؟', 'Which tickets are still open?')}
              </button>

              <button
                type="button"
                onClick={() => {
                  setAiOpen(false)
                  navigate('/ai-assistant', { state: { initialPrompt: text('ما الأجهزة ذات مستوى الخطورة المرتفع؟', 'Which devices have a high risk level?') } })
                }}
              >
                {text('ما الأجهزة ذات مستوى الخطورة المرتفع؟', 'Which devices have a high risk level?')}
              </button>

              <Link
                to="/ai-assistant"
                onClick={() => setAiOpen(false)}
                className="mt-1 inline-flex items-center justify-center rounded-lg border border-teal-200 bg-teal-50 px-3 py-2 text-xs font-bold text-[#0e7560] hover:bg-teal-100"
              >
                {text('فتح صفحة المساعد الكاملة', 'Open the full assistant page')}
              </Link>
            </div>
          </div>

          <form
            className="ai-assistant-composer"
            onSubmit={(event) => {
              event.preventDefault()
              const trimmed = message.trim()
              if (!trimmed) return
              setMessage('')
              setAiOpen(false)
              navigate('/ai-assistant', { state: { initialPrompt: trimmed } })
            }}
          >
            <input
              type="text"
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              placeholder={text('اكتب سؤالك هنا...', 'Type your question here...')}
              aria-label={text('اكتب سؤالك للمساعد', 'Type a question for the assistant')}
            />

            <button
              type="submit"
              disabled={!message.trim()}
              aria-label={text('إرسال السؤال', 'Send question')}
              title={text('فتح المحادثة في المساعد الذكي', 'Open conversation in the AI assistant')}
            >
              <Send size={18} />
            </button>
          </form>

          <p className="ai-assistant-note">
            {text('قد تحتوي إجابات الذكاء الاصطناعي على أخطاء. راجعها قبل التصرف.', 'AI answers can contain mistakes. Check them before acting.')}
          </p>
        </section>
      )}
    </div>
  )
}

export default DashboardLayout
