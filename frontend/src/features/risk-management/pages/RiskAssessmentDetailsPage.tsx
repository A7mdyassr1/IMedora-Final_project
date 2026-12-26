import LoadingState from '../../../components/ui/loading-state'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Pencil, RotateCw, ShieldCheck } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { riskService } from '../../../services/risk.service'
import type { RiskAssessment, RiskAssessmentPage, RiskCallerContext } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayDepartmentName, displayDeviceName } from '../../../locales/displayLabels'
import RiskAssessmentForm from '../components/RiskAssessmentForm'
import RiskAssessmentList from '../components/RiskAssessmentList'
import RiskLevelBadge from '../components/RiskLevelBadge'

function formatDate(value: string, locale: string) {
  return new Intl.DateTimeFormat(locale, { dateStyle: 'full', timeStyle: 'short' }).format(new Date(value))
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs font-semibold text-slate-400">{label}</dt><dd className="mt-1 break-words text-sm font-semibold leading-6 text-slate-800">{children}</dd></div>
}

export default function RiskAssessmentDetailsPage() {
  const { assessmentId } = useParams<{ assessmentId: string }>()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const location = useLocation()
  const caller = useMemo<RiskCallerContext | null>(() => user ? ({
    user_id: user.id, full_name: user.full_name, organization_id: user.organization_id,
    hospital_id: user.hospital_id, role: user.role,
  }) : null, [user])
  const canRead = Boolean(caller && ['admin', 'biomedical_engineer', 'technician'].includes(caller.role))
  const canWrite = Boolean(caller && ['admin', 'biomedical_engineer'].includes(caller.role))
  const [assessment, setAssessment] = useState<RiskAssessment | null>(null)
  const [history, setHistory] = useState<RiskAssessmentPage | null>(null)
  const [loadedKey, setLoadedKey] = useState('')
  const [errorKey, setErrorKey] = useState('')
  const [editing, setEditing] = useState(false)
  const [retryKey, setRetryKey] = useState(0)
  const routeState = location.state as { notice?: string; noticeKey?: string } | null
  const notice = routeState?.noticeKey === 'created'
    ? text('تم تسجيل التقييم بنجاح.', 'Assessment recorded successfully.')
    : routeState?.notice
  const retry = useCallback(() => setRetryKey((value) => value + 1), [])
  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${assessmentId ?? ''}:${retryKey}`
  const loading = Boolean(canRead && assessmentId && loadedKey !== requestKey && errorKey !== requestKey)
  const error = errorKey === requestKey

  useEffect(() => {
    let active = true
    if (!caller || !canRead || !assessmentId) return () => { active = false }
    riskService.getAssessment(assessmentId, caller)
      .then(async (result) => {
        const historyPage = await riskService.listDeviceHistory(result.device.id, 1, 10, caller!)
        if (active) { setAssessment(result); setHistory(historyPage); setLoadedKey(requestKey) }
      })
      .catch(() => { if (active) { setAssessment(null); setHistory(null); setErrorKey(requestKey) } })
    return () => { active = false }
  }, [caller, canRead, assessmentId, retryKey, requestKey])

  const canCorrect = Boolean(canWrite && assessment && !assessment.device.is_archived)
  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft

  return <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-[1400px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('تفاصيل التقييم', 'Assessment details')}
      title={text('تفاصيل تقييم المخاطر', 'Risk assessment details')}
      description={assessment ? `${displayDeviceName(assessment.device.name, language)} · ${assessment.device.device_code}` : text('عرض بيانات التقييم وسجل الجهاز.', 'View assessment details and device history.')}
      actions={<Link to={assessment ? `/risk-management/devices/${encodeURIComponent(assessment.device.id)}` : '/risk-management'} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50]"><BackIcon size={16} aria-hidden="true" />{text('سجل الجهاز', 'Device history')}</Link>}
    />
    {!canRead ? <section role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-center text-sm text-amber-900">{text('لا تملك صلاحية عرض تقييمات المخاطر.', 'You do not have permission to view risk assessments.')}</section> : loading ? <LoadingState label={text('جارٍ تحميل التقييم...', 'Loading assessment...')} className="rounded-2xl border border-slate-200 bg-white" /> : error || !assessment ? <div role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-center text-sm text-rose-800"><p>{text('تعذر العثور على التقييم أو لا تملك صلاحية عرضه.', 'Assessment could not be found or you do not have permission to view it.')}</p><button type="button" onClick={retry} className="mt-3 inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div> : <>
      {notice && <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800">{notice}</p>}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
          <div className="flex items-center gap-3"><span className="grid h-11 w-11 place-items-center rounded-xl bg-teal-50 text-teal-800"><ShieldCheck size={20} aria-hidden="true" /></span><div><h2 className="font-extrabold text-[#173b50]">{text('بيانات التقييم', 'Assessment details')}</h2><p className="mt-0.5 text-xs text-slate-500">{text('معرّف التقييم:', 'Assessment ID:')} <span dir="ltr" className="font-mono">{assessment.id}</span></p></div></div>
          <div className="flex items-center gap-2"><RiskLevelBadge level={assessment.risk_level} />{canCorrect && <button type="button" onClick={() => setEditing((value) => !value)} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-3 text-xs font-bold text-slate-700 hover:bg-slate-50"><Pencil size={14} aria-hidden="true" />{editing ? text('إلغاء التصحيح', 'Cancel edit') : text('تصحيح التقييم', 'Correct assessment')}</button>}</div>
        </div>
        {editing && <div className="mt-4 rounded-xl border border-teal-100 bg-teal-50/40 p-4"><h3 className="mb-3 text-sm font-bold text-[#173b50]">{text('تصحيح بيانات التقييم', 'Correct assessment details')}</h3><RiskAssessmentForm assessment={assessment} onSaved={(saved) => { setAssessment(saved); setEditing(false); retry() }} /></div>}
        <dl className="mt-4 grid gap-x-5 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
          <Field label={text('الجهاز', 'Device')}><Link className="text-teal-800 underline underline-offset-2" to={`/devices/${encodeURIComponent(assessment.device.id)}`}>{displayDeviceName(assessment.device.name, language)}</Link></Field>
          <Field label={text('رمز الجهاز', 'Device code')}><span dir="ltr" className="font-mono">{assessment.device.device_code}</span></Field>
          <Field label={text('القسم', 'Department')}>{displayDepartmentName(assessment.device.department_name, language)}</Field>
          <Field label={text('مستوى الخطورة الحالي للجهاز', 'Current device risk level')}>{assessment.device.current_risk_level ? <RiskLevelBadge level={assessment.device.current_risk_level} /> : text('غير محدد', 'Not specified')}</Field>
          <Field label={text('تاريخ التقييم', 'Assessed at')}>{formatDate(assessment.assessed_at, locale)}</Field>
          <Field label={text('مقيّم المخاطر', 'Risk assessor')}>{displayDemoPersonName(assessment.assessed_by.name, language)}</Field>
          <Field label={text('تاريخ التسجيل', 'Created at')}>{formatDate(assessment.created_at, locale)}</Field>
          <Field label={text('آخر تعديل', 'Last updated')}>{formatDate(assessment.updated_at, locale)}</Field>
          <div className="sm:col-span-2 xl:col-span-3"><Field label={text('الملاحظات', 'Notes')}>{assessment.notes || text('لا توجد ملاحظات.', 'No notes.')}</Field></div>
        </dl>
        {assessment.device.is_archived && <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">{text('الجهاز مؤرشف؛ يمكن عرض سجلاته السابقة دون إنشاء تقييمات أو تصحيحها.', 'This device is archived; historical records are read-only.')}</p>}
      </section>
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2"><div><h2 className="font-extrabold text-[#173b50]">{text('سجل تقييمات الجهاز', 'Device assessment history')}</h2><p className="mt-1 text-xs text-slate-500">{text('التقييمات السابقة مرتبة من الأحدث إلى الأقدم.', 'Previous assessments ordered from newest to oldest.')}</p></div><Link to={`/risk-management/devices/${encodeURIComponent(assessment.device.id)}`} className="text-xs font-bold text-teal-800 underline">{text('عرض السجل كاملًا', 'View full history')}</Link></div>
        <RiskAssessmentList items={history?.items.filter((item) => item.id !== assessment.id) ?? []} loading={false} emptyMessage={text('لا توجد تقييمات سابقة لهذا الجهاز.', 'No previous assessments for this device.')} />
      </section>
    </>}
  </main>
}
