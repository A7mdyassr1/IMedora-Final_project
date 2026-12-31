import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import { useQACaller } from '../hooks/useQAData'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import QARecordForm from '../components/QARecordForm'

export default function QARecordFormPage() {
  const { caller, canWrite } = useQACaller()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const deviceId = params.get('deviceId') ?? undefined
  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft

  return <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-4xl flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('فحص جديد', 'New QA check')}
      title={text('تسجيل فحص ضمان الجودة', 'Record quality assurance check')}
      description={text('سجّل نوع الفحص ونتيجته وموعد المتابعة عند الحاجة.', 'Record the check type, outcome, and next follow-up date if needed.')}
      actions={<Link to="/quality-assurance" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50]"><BackIcon size={16} aria-hidden="true" />{text('العودة إلى ضمان الجودة', 'Back to quality assurance')}</Link>}
    />
    {!caller || !canWrite ? <section role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-center text-sm text-amber-900">{text('لا تملك صلاحية تسجيل سجلات ضمان الجودة.', 'You do not have permission to record quality assurance checks.')}</section> : <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-6"><QARecordForm initialDeviceId={deviceId} onSaved={(record) => navigate(`/quality-assurance/records/${encodeURIComponent(record.id)}`, { replace: true, state: { noticeKey: 'created' } })} /></section>}
  </main>
}
