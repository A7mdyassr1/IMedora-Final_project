import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Eye, EyeOff, LoaderCircle } from 'lucide-react'

import { useLanguage } from '../../locales/languageStore'
import type { TranslationKey } from '../../locales/translations'
import { identifierProblem, keepFieldFocus, passwordProblem, type LoginPhase, type PlugTarget } from './loginScene'

export interface LoginFailure { message: TranslationKey }

interface Props {
  phase: LoginPhase
  /** A new object for every failed attempt. */
  failure: LoginFailure | null
  reduced: boolean
  onLogin: (email: string, password: string) => void
  onField: (field: PlugTarget | null) => void
  onKeystroke: () => void
  onForgot: () => void
}

export default function LoginForm({ phase, failure, reduced, onLogin, onField, onKeystroke, onForgot }: Props) {
  const { t, language } = useLanguage()
  const formRef = useRef<HTMLFormElement>(null)
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)
  const submitRef = useRef<HTMLButtonElement>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [capsLock, setCapsLock] = useState(false)
  // A field shows its message only after it was left or the form was submitted.
  const [checked, setChecked] = useState({ email: false, password: false })
  const busy = phase !== 'idle'
  const wrongCredentials = failure?.message === 'loginErrorCredentials'
  const emailError = checked.email ? identifierProblem(email) : null
  const passwordError = checked.password ? passwordProblem(password) : null

  useEffect(() => {
    if (!failure) return
    if (failure.message !== 'loginErrorCredentials') {
      submitRef.current?.focus() // nothing to correct: ready to try again
      return
    }
    passwordRef.current?.focus()
    passwordRef.current?.select()
    if (!reduced) {
      formRef.current?.animate?.(
        [0, -6, 5, -3, 2, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 380, easing: 'ease-out' },
      )
    }
  }, [failure, reduced])

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (busy) return
    setChecked({ email: true, password: true })
    if (identifierProblem(email)) emailRef.current?.focus()
    else if (passwordProblem(password)) passwordRef.current?.focus()
    else onLogin(email, password)
  }
  const checkCapsLock = (event: KeyboardEvent) => setCapsLock(event.getModifierState('CapsLock'))
  const notes = (...ids: (string | false | null)[]) => ids.filter(Boolean).join(' ') || undefined

  return (
    <form ref={formRef} onSubmit={submit} className="login-form" noValidate aria-busy={busy}>
      <div className="login-field">
        <label htmlFor="login-email">{t('loginIdentifier')}</label>
        <input
          ref={emailRef}
          id="login-email"
          name="username"
          type="text"
          value={email}
          onChange={(event) => { setEmail(event.target.value); onKeystroke() }}
          onFocus={() => onField('login-email')}
          onBlur={() => { onField(null); setChecked((now) => ({ ...now, email: true })) }}
          dir={email && language === 'ar' ? 'ltr' : undefined}
          placeholder={t('loginIdentifierPlaceholder')}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          readOnly={busy}
          aria-invalid={wrongCredentials || !!emailError || undefined}
          aria-describedby={notes(emailError && 'login-email-error', wrongCredentials && 'login-error')}
          required
        />
        {emailError && <p id="login-email-error" className="login-field-error">{t(emailError)}</p>}
      </div>

      <div className="login-field">
        <label htmlFor="login-password">{t('password')}</label>
        <div className="password-wrapper">
          <input
            ref={passwordRef}
            id="login-password"
            name="password"
            type={showPassword ? 'text' : 'password'}
            value={password}
            onChange={(event) => { setPassword(event.target.value); onKeystroke() }}
            onKeyDown={checkCapsLock}
            onKeyUp={checkCapsLock}
            onFocus={() => onField('login-password')}
            onBlur={() => { onField(null); setCapsLock(false); setChecked((now) => ({ ...now, password: true })) }}
            placeholder={t('passwordPlaceholder')}
            autoComplete="current-password"
            autoCapitalize="none"
            spellCheck={false}
            readOnly={busy}
            aria-invalid={wrongCredentials || !!passwordError || undefined}
            aria-describedby={notes(passwordError && 'login-password-error', capsLock && 'login-caps', wrongCredentials && 'login-error')}
            required
          />
          <button
            type="button"
            className="password-toggle"
            onMouseDown={keepFieldFocus}
            onClick={() => setShowPassword(!showPassword)}
            aria-label={t(showPassword ? 'hidePassword' : 'showPassword')}
          >
            {showPassword ? <EyeOff size={20} aria-hidden="true" /> : <Eye size={20} aria-hidden="true" />}
          </button>
        </div>
        {passwordError && <p id="login-password-error" className="login-field-error">{t(passwordError)}</p>}
        <p id="login-caps" className="login-caps" role="status">{capsLock ? t('capsLockOn') : ''}</p>
        <button type="button" className="login-link" onMouseDown={keepFieldFocus} onClick={onForgot} disabled={busy}>{t('forgotPassword')}</button>
      </div>

      {failure && <div id="login-error" className="login-error" role="alert">{t(failure.message)}</div>}

      <button ref={submitRef} id="login-submit" type="submit" className="login-submit" onMouseDown={keepFieldFocus} disabled={busy}>
        {phase === 'loading' && <LoaderCircle size={18} className="login-spinner" aria-hidden="true" />}
        {phase === 'success' ? t('loginStatusSuccess') : busy ? t('loginStatusLoading') : t('loginButton')}
      </button>
    </form>
  )
}
