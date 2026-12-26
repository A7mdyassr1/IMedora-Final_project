import { Home, RotateCw, TriangleAlert } from 'lucide-react'
import { Link, useRouteError } from 'react-router-dom'

import { getLanguageDirection } from '../../locales/direction.utils'
import { useLanguage } from '../../locales/languageStore'

/** Shown by the router in place of a page that failed. Technical details only while developing. */
export default function PageError({ fullScreen = false }: { fullScreen?: boolean }) {
  const error = useRouteError()
  const { language, text } = useLanguage()
  const details = import.meta.env.DEV ? error instanceof Error ? error.stack ?? error.message : JSON.stringify(error, null, 2) : null
  return (
    <div role="alert" dir={getLanguageDirection(language)} className={`flex flex-col items-center justify-center gap-4 p-6 text-center ${fullScreen ? 'min-h-dvh' : 'min-h-[60vh]'}`}>
      <span className="grid h-14 w-14 place-items-center rounded-full bg-amber-50 text-amber-800"><TriangleAlert size={24} aria-hidden="true" /></span>
      <h1 className="text-lg font-extrabold text-[#173b50]">{text('تعذر عرض هذه الصفحة', 'This page could not be shown')}</h1>
      <p className="max-w-md text-sm leading-6 text-slate-600">{text('حدث خطأ غير متوقع. باقي أقسام النظام تعمل بشكل طبيعي.', 'Something went wrong. The rest of the system still works.')}</p>
      <div className="flex flex-wrap justify-center gap-2">
        {/* A full reload also recovers from a page file that could not be downloaded. */}
        <button type="button" onClick={() => window.location.reload()} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560]"><RotateCw size={16} aria-hidden="true" />{text('إعادة المحاولة', 'Try again')}</button>
        <Link to="/dashboard" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-slate-700"><Home size={16} aria-hidden="true" />{text('الرجوع للرئيسية', 'Back to home')}</Link>
      </div>
      {details && <pre dir="ltr" className="max-h-72 w-full max-w-3xl overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 text-start text-xs text-slate-700">{details}</pre>}
    </div>
  )
}
