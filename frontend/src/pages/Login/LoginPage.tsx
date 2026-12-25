import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Eye, EyeOff, ShieldCheck } from 'lucide-react'
import { useAuth } from '../../features/auth/context/AuthContext'
import { ApiError } from '../../services/apiClient'
import imedoraLogo from '../../assets/imedora-logo-png.png'
import { useLanguage } from '../../locales/languageStore'
import { getLanguageDirection } from '../../locales/direction.utils'
import LanguageSwitcher from '../../components/LanguageSwitcher'
import './LoginPage.css'

function LoginPage() {
  const { login, isAuthenticated, sessionExpired } = useAuth()
  const { t, text, language } = useLanguage()
  const direction = getLanguageDirection(language)
  const navigate = useNavigate()
  const [currentYear] = useState(() => new Date().getFullYear())

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setIsLoading(true)

    try {
      await login({
        identifier: email,
        password,
      })

      navigate('/dashboard', { replace: true })
    } catch (err) {
      const status = err instanceof ApiError ? err.status : -1
      if (status === 401) setError(text('البريد الإلكتروني أو كلمة المرور غير صحيحة', 'Incorrect email address or password.'))
      else if (status === 429) setError(text('محاولات كثيرة. انتظر قليلًا ثم أعد المحاولة.', 'Too many attempts. Wait a moment and try again.'))
      else if (status === 0 || status >= 500) setError(text('تعذر الوصول إلى الخادم. حاول مرة أخرى.', 'The server could not be reached. Please try again.'))
      else setError(text('تعذر تسجيل الدخول. حاول مرة أخرى.', 'Could not sign in. Please try again.'))
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <main className="login-page" dir={direction}>
      <LanguageSwitcher />
      <div className="login-decoration login-decoration-top" />
      <div className="login-decoration login-decoration-bottom" />
      <section className="login-card">
        <aside className="login-welcome">
          <div className="welcome-content">
            <div className="login-brand">
              <img src={imedoraLogo} alt={text('شعار IMedora', 'IMedora logo')} />
            </div>
            <h1>{t('welcome')}</h1>
            <p>
              {text('إدارة أذكى للأجهزة الطبية', 'Smarter medical equipment management')}
              <br />
              {text('ومتابعة أفضل لمنظومة الصيانة والجودة', 'Better oversight of maintenance and quality')}
              <br />
              {text('كل أدوات إدارة الأجهزة الطبية والصيانة والجودة في مكان واحد.', 'All biomedical equipment, maintenance, and QA tools in one place.')}
            </p>
            <div className="welcome-divider" />
            <span className="welcome-caption">Biomedical Engineering Management</span>
          </div>

          <div className="welcome-footer">
            <ShieldCheck size={18} />
            <span>{text('بيئة عمل مخصصة للمؤسسات الطبية', 'Dedicated workspace for healthcare institutions')}</span>
          </div>

          <span className="welcome-shape shape-one" />
          <span className="welcome-shape shape-two" />
          <span className="welcome-shape shape-three" />
        </aside>

        <section className="login-form-section">
          <div className="login-form-content">
            <div className="form-heading">
              <span className="form-eyebrow">IMEDORA PLATFORM</span>
              <h2>{t('loginTitle')}</h2>
              <p>{text('سجّل الدخول للوصول إلى لوحة التحكم الهندسية', 'Sign in to access the biomedical engineering dashboard')}</p>
            </div>

            {sessionExpired && !error && <p role="status" className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">{text('انتهت جلستك. سجّل الدخول مرة أخرى.', 'Your session has ended. Please sign in again.')}</p>}

            <form onSubmit={handleSubmit} className="login-form">

              <div className="login-field">
                <label htmlFor="login-email">{t('email')}</label>
                <input
                  id="login-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder={t('emailPlaceholder')}
                  autoComplete="username"
                  required
                />
              </div>

              <div className="login-field">
                <label htmlFor="login-password">{t('password')}</label>

                <div className="password-wrapper">
                  <input
                    id="login-password"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={t('passwordPlaceholder')}
                    autoComplete="current-password"
                    required
                  />

                  <button
                    type="button"
                    className="password-toggle"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={
                      showPassword
                        ? text('إخفاء كلمة المرور', 'Hide password')
                        : text('إظهار كلمة المرور', 'Show password')
                    }
                  >
                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </div>

              {error && (
                <div className="login-error" role="alert">
                  {error}
                </div>
              )}

              <button
                type="submit"
                className="login-submit"
                disabled={isLoading}
              >
                {isLoading ? text('جارٍ تسجيل الدخول...', 'Signing in...') : t('loginButton')}
              </button>

            </form>

            <div className="login-security">
              <ShieldCheck size={18} />
              <span>{text('دخول آمن للمستخدمين المصرح لهم فقط', 'Secure access for authorized users only')}</span>
            </div>

            <div className="login-copyright">
              © {currentYear} IMedora. {t('copyright')}
            </div>
          </div>
        </section>

      </section>
    </main>
  )
}

export default LoginPage
