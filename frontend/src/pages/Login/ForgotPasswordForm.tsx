import { useEffect, useRef, useState, type FormEvent } from 'react'
import { LoaderCircle } from 'lucide-react'

import { useLanguage } from '../../locales/languageStore'
import type { TranslationKey } from '../../locales/translations'
import { authService } from '../../services/auth.service'
import { emailProblem, keepFieldFocus, loginErrorKey, type PlugTarget } from './loginScene'

interface Props {
  onField: (field: PlugTarget | null) => void
  onKeystroke: () => void
  onBack: () => void
}

/** Asks an administrator for a new password (POST /auth/forgot-password). Never says whether the account exists. */
export default function ForgotPasswordForm({ onField, onKeystroke, onBack }: Props) {
  const { t, language } = useLanguage()
  const emailRef = useRef<HTMLInputElement>(null)
  const sendingRef = useRef(false)
  const [email, setEmail] = useState('')
  const [checked, setChecked] = useState(false) // the message shows only after the field was left or submitted
  const [state, setState] = useState<'ready' | 'sending' | 'sent'>('ready')
  const [error, setError] = useState<TranslationKey | null>(null)

  const emailError = checked ? emailProblem(email) : null

  useEffect(() => { emailRef.current?.focus() }, [])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (sendingRef.current) return
    setChecked(true)
    if (emailProblem(email)) { emailRef.current?.focus(); return }
    sendingRef.current = true
    setState('sending')
    setError(null)
    try {
      await authService.requestPasswordReset(email)
      setState('sent')
    } catch (reason) {
      const key = loginErrorKey(reason)
      setError(key === 'loginErrorOther' || key === 'loginErrorCredentials' ? 'forgotFailed' : key)
      setState('ready')
    } finally {
      sendingRef.current = false
    }
  }

  return (
    <form onSubmit={submit} className="login-form" noValidate aria-busy={state === 'sending'}>
      <div className="login-field">
        <label htmlFor="login-email">{t('email')}</label>
        <input
          ref={emailRef}
          id="login-email"
          name="username"
          type="email"
          value={email}
          onChange={(event) => { setEmail(event.target.value); setState('ready'); onKeystroke() }}
          onFocus={() => onField('login-email')}
          onBlur={() => { onField(null); setChecked(true) }}
          dir={email && language === 'ar' ? 'ltr' : undefined}
          placeholder={t('emailPlaceholder')}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={255}
          readOnly={state === 'sending'}
          aria-invalid={!!emailError || undefined}
          aria-describedby={emailError ? 'login-email-error' : undefined}
          required
        />
        {emailError && <p id="login-email-error" className="login-field-error">{t(emailError)}</p>}
      </div>
      {error && <div className="login-error" role="alert">{t(error)}</div>}
      <p role="status" className={state === 'sent' ? 'login-notice' : 'sr-only'}>{state === 'sent' ? t('forgotSent') : ''}</p>
      <button id="login-submit" type="submit" className="login-submit" onMouseDown={keepFieldFocus} disabled={state !== 'ready'}>
        {state === 'sending' && <LoaderCircle size={18} className="login-spinner" aria-hidden="true" />}
        {t(state === 'sending' ? 'forgotSending' : 'forgotSubmit')}
      </button>
      <button type="button" className="login-link login-back" onMouseDown={keepFieldFocus} onClick={onBack}>{t('forgotBack')}</button>
    </form>
  )
}
