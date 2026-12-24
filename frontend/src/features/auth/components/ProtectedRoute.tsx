import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'

function ProtectedRoute() {
  const { isAuthenticated, isLoading, restoreFailed, retryRestore, logout } = useAuth()
  const { t, text } = useLanguage()

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p>{t('checkingAuthentication')}</p>
      </div>
    )
  }

  if (!isAuthenticated && restoreFailed) {
    return (
      <div role="alert" className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center text-sm text-slate-700">
        <p>{text('تعذر الوصول إلى الخادم للتحقق من جلستك.', 'The server could not be reached to check your session.')}</p>
        <div className="flex gap-2">
          <button type="button" onClick={retryRestore} className="rounded-lg bg-[#149978] px-4 py-2 font-bold text-white">{t('retry')}</button>
          <button type="button" onClick={logout} className="rounded-lg border border-slate-300 px-4 py-2 font-bold">{t('logout')}</button>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  return <Outlet />
}

export default ProtectedRoute
