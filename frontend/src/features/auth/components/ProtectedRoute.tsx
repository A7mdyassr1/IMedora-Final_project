import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import { AppLoader } from '../../../components/ui/loading-state'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { useAuth } from '../context/AuthContext'

/** Shows its content only to a signed-in user. The backend checks every request again. */
export default function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading, restoreFailed, signedOut, retryRestore, logout } = useAuth()
  const { language, t, text } = useLanguage()
  const { pathname, search, hash } = useLocation()

  if (isLoading) {
    return <div dir={getLanguageDirection(language)}><AppLoader label={t('checkingAuthentication')} /></div>
  }

  // The saved sign-in may still be valid: the server only did not answer.
  if (!isAuthenticated && restoreFailed) {
    return (
      <div role="alert" dir={getLanguageDirection(language)} className="flex min-h-dvh flex-col items-center justify-center gap-4 p-6 text-center text-sm text-slate-700">
        <p>{text('تعذر الوصول إلى الخادم للتحقق من جلستك.', 'The server could not be reached to check your session.')}</p>
        <div className="flex gap-2">
          <button type="button" onClick={retryRestore} className="min-h-10 rounded-lg bg-[#117d64] px-4 font-bold text-white">{t('retry')}</button>
          <button type="button" onClick={logout} className="min-h-10 rounded-lg border border-slate-300 px-4 font-bold">{t('logout')}</button>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    // After signing in the user continues here - but not the next user, after someone signed out.
    return <Navigate to="/login" replace state={signedOut ? undefined : { from: pathname + search + hash }} />
  }

  return <>{children}</>
}
