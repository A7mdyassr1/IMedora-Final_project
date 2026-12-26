import { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ShieldCheck } from 'lucide-react'

import { useAuth } from '../../features/auth/context/AuthContext'
import imedoraMark from '../../assets/imedora-mark.svg'
import imedoraLogo from '../../assets/imedora-logo.svg'
import LanguageSwitcher from '../../components/LanguageSwitcher'
import { getLanguageDirection } from '../../locales/direction.utils'
import { useLanguage } from '../../locales/languageStore'
import ConnectorCable from './ConnectorCable'
import ForgotPasswordForm from './ForgotPasswordForm'
import LoginForm, { type LoginFailure } from './LoginForm'
import MonitorScene from './MonitorScene'
import SceneBoundary from './SceneBoundary'
import {
  FLATLINE_MS, SUCCESS_MS, SUCCESS_REDUCED_MS, createSignal, loginErrorKey, useReducedMotion,
  type LoginPhase, type PlugTarget,
} from './loginScene'
import './LoginPage.css'

function LoginPage() {
  const { login, isAuthenticated, sessionExpired } = useAuth()
  const { t, language } = useLanguage()
  const navigate = useNavigate()
  // The page that asked for a sign-in (ProtectedRoute); always an address inside the application.
  const target = (useLocation().state as { from?: string } | null)?.from ?? '/dashboard'
  const reduced = useReducedMotion()
  const [currentYear] = useState(() => new Date().getFullYear())
  const [keystroke] = useState(createSignal)
  const [beat] = useState(createSignal)

  const [view, setView] = useState<'login' | 'forgot'>('login')
  const [phase, setPhase] = useState<LoginPhase>('idle')
  const [failure, setFailure] = useState<LoginFailure | null>(null)
  const [flat, setFlat] = useState(false)
  const [focused, setFocused] = useState<PlugTarget | null>(null)
  const [plug, setPlug] = useState<PlugTarget>('login-email')

  const cardRef = useRef<HTMLDivElement>(null)
  const sectionRef = useRef<HTMLElement>(null)
  const portRef = useRef<HTMLSpanElement>(null)
  const submitting = useRef(false)
  const timers = useRef<number[]>([])
  useEffect(() => () => { timers.current.forEach(clearTimeout); timers.current = [] }, [])

  const onField = useCallback((field: PlugTarget | null) => {
    setFocused(field)
    // Stays in the last field when the focus leaves the form, and in the button while signing in.
    if (field && !submitting.current) setPlug(field)
  }, [])

  const handleLogin = async (email: string, password: string) => {
    if (submitting.current) return
    submitting.current = true
    setFailure(null)
    setFlat(false)
    setPhase('loading')
    setPlug('login-submit')
    try {
      await login({ identifier: email, password })
      setPhase('success')
      // The redirect waits for this timer only, never for the animation itself.
      timers.current.push(window.setTimeout(() => navigate(target, { replace: true }), reduced ? SUCCESS_REDUCED_MS : SUCCESS_MS))
    } catch (reason) {
      const message = loginErrorKey(reason)
      submitting.current = false
      setPhase('idle')
      setFailure({ message })
      if (message === 'loginErrorCredentials') {
        setPlug('login-password')
        setFlat(true)
        timers.current.push(window.setTimeout(() => setFlat(false), FLATLINE_MS))
      }
    }
  }

  const showView = (next: 'login' | 'forgot') => {
    setFailure(null)
    setFocused(null)
    setPlug('login-email')
    setView(next)
  }

  // Already signed in (or a saved session was restored). While this page signs in, the timer above redirects.
  if (isAuthenticated && phase === 'idle') {
    return <Navigate to={target} replace />
  }

  const status = t(
    phase === 'success' ? 'loginStatusSuccess'
      : phase === 'loading' ? 'loginStatusLoading'
        : focused === 'login-email' ? 'loginStatusEmail'
          : focused === 'login-password' ? 'loginStatusPassword' : 'loginStatusIdle',
  )
  const mode = phase === 'success' ? 'success' : phase === 'loading' ? 'fast' : flat ? 'flat' : 'live'

  return (
    <main className="login-page" dir={getLanguageDirection(language)}>
      <LanguageSwitcher />
      <div ref={cardRef} className={`login-card${phase === 'success' ? ' is-leaving' : ''}`}>
        <aside className="login-brand-panel">
          <picture className="login-logo">
            <source media="(max-width: 900px)" srcSet={imedoraMark} />
            <img src={imedoraLogo} alt="IMedora" />
          </picture>
          <div className="login-brand-text">
            <h1>{t('welcome')}</h1>
            <p>{t('loginTagline')}</p>
          </div>
          <SceneBoundary>
            <MonitorScene mode={mode} status={status} keystroke={keystroke} beat={beat} reduced={reduced} portRef={portRef} />
          </SceneBoundary>
        </aside>

        <section ref={sectionRef} className="login-form-section">
          <div className="login-form-content">
            <div className="form-heading">
              <h2>{t(view === 'login' ? 'loginTitle' : 'forgotTitle')}</h2>
              <p>{t(view === 'login' ? 'loginSubtitle' : 'forgotIntro')}</p>
            </div>

            {view === 'login' && sessionExpired && !failure && phase === 'idle' && (
              <p role="status" className="login-notice login-notice-warning">{t('sessionEnded')}</p>
            )}

            {view === 'login' ? (
              <LoginForm
                phase={phase}
                failure={failure}
                reduced={reduced}
                onLogin={(email, password) => void handleLogin(email, password)}
                onField={onField}
                onKeystroke={keystroke.emit}
                onForgot={() => showView('forgot')}
              />
            ) : (
              <ForgotPasswordForm onField={onField} onKeystroke={keystroke.emit} onBack={() => showView('login')} />
            )}

            <div className="login-security">
              <ShieldCheck size={18} aria-hidden="true" />
              <span>{t('loginSecurity')}</span>
            </div>
            <p className="login-copyright">© {currentYear} <bdi>IMedora</bdi>. {t('copyright')}</p>
            <p className="sr-only" role="status">{phase === 'idle' ? '' : status}</p>
          </div>
        </section>

        <SceneBoundary>
          <ConnectorCable
            cardRef={cardRef} sectionRef={sectionRef} portRef={portRef}
            target={plug} layout={`${view}-${language}`} keystroke={keystroke} beat={beat} reduced={reduced}
          />
        </SceneBoundary>
      </div>
    </main>
  )
}

export default LoginPage
