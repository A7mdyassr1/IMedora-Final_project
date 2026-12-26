import LoadingState from '../../../components/ui/loading-state'
import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, ClipboardCheck, Pencil, RotateCw } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import { qualityAssuranceService } from '../../../services/qualityAssurance.service'
import type { QARecord, QARecordPage } from '../../../types/qualityAssurance.types'
import { useQACaller } from '../hooks/useQAData'
import { getQATypeLabel } from '../data/qaLabels'
import QAStatusBadge from '../components/QAStatusBadge'
import QARecordForm from '../components/QARecordForm'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayDepartmentName, displayDeviceName, displayRoleLabel } from '../../../locales/displayLabels'

function formatDate(value: string | null | undefined, locale: string, fallback: string): string {
  if (!value) return fallback
  return new Intl.DateTimeFormat(locale, { dateStyle: 'full', timeStyle: 'short' }).format(new Date(value))
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="min-w-0"><dt className="text-xs font-semibold text-slate-400">{label}</dt><dd className="mt-1 break-words text-sm font-semibold leading-6 text-slate-800">{children}</dd></div>
}

export default function QARecordDetailsPage() {
  const { recordId } = useParams<{ recordId: string }>()
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const { caller, canRead, canWrite } = useQACaller()
  const location = useLocation()
  const [record, setRecord] = useState<QARecord | null>(null)
  const [history, setHistory] = useState<QARecordPage | null>(null)
  const [loadedKey, setLoadedKey] = useState('')
  const [errorKey, setErrorKey] = useState('')
  const [editing, setEditing] = useState(false)
  const [retryKey, setRetryKey] = useState(0)
  const routeState = location.state as { notice?: string; noticeKey?: string } | null
  const [noticeKey, setNoticeKey] = useState<string | null>(routeState?.noticeKey ?? null)
  const notice = noticeKey === 'created'
    ? text('تم تسجيل فحص ضمان الجودة بنجاح.', 'Quality assurance check recorded successfully.')
    : noticeKey === 'updated'
      ? text('تم حفظ التعديلات بنجاح.', 'Changes saved successfully.')
      : routeState?.notice ?? ''
  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${recordId ?? ''}:${retryKey}`
  const loading = Boolean(caller && canRead && recordId) && loadedKey !== requestKey && errorKey !== requestKey
  const error = errorKey === requestKey
  const retry = useCallback(() => setRetryKey((value) => value + 1), [])

  useEffect(() => {
    let active = true
    if (!caller || !canRead || !recordId) return () => { active = false }
    async function load() {
      try {
        const result = await qualityAssuranceService.getRecord(recordId!, caller!)
        const records = await qualityAssuranceService.listDeviceHistory(result.device.id, 1, 10, undefined, caller!)
        if (active) {
          setRecord(result)
          setHistory(records)
          setLoadedKey(requestKey)
        }
      } catch {
        if (active) {
          setRecord(null)
          setHistory(null)
          setErrorKey(requestKey)
        }
      }
    }
    void load()
    return () => { active = false }
  }, [caller, canRead, recordId, requestKey])

  const canCorrect = Boolean(canWrite && record && !record.device.is_archived)
  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft
  const notSpecified = text('غير محدد', 'Not specified')

  return <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-[1400px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('تفاصيل السجل', 'Record details')}
      title={text('تفاصيل سجل ضمان الجودة', 'Quality assurance record details')}
      description={record ? `${displayDeviceName(record.device.name, language)} · ${record.device.device_code}` : text('عرض بيانات الفحص ونتيجته.', 'View check details and outcome.')}
      actions={<Link to="/quality-assurance" className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50]"><BackIcon size={16} aria-hidden="true" />{text('سجلات ضمان الجودة', 'QA records')}</Link>}
    />
    {!caller || !canRead ? <section role="alert" className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-center text-sm text-amber-900">{text('لا تملك صلاحية عرض سجلات ضمان الجودة.', 'You do not have permission to view quality assurance records.')}</section> : loading ? <LoadingState label={text('جارٍ تحميل سجل ضمان الجودة...', 'Loading quality assurance record...')} className="rounded-2xl border border-slate-200 bg-white" /> : error || !record ? <div role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-center text-sm text-rose-800"><p>{text('تعذر العثور على السجل أو لا تملك صلاحية عرضه.', 'Record not found or you do not have permission to view it.')}</p><button type="button" onClick={retry} className="mt-3 inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div> : <>
      {notice && <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800">{notice}</p>}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4"><div className="flex items-center gap-3"><span className="grid size-11 place-items-center rounded-xl bg-teal-50 text-teal-800"><ClipboardCheck size={20} aria-hidden="true" /></span><div><h2 className="font-extrabold text-[#173b50]">{text('بيانات الفحص', 'Check details')}</h2><p className="mt-0.5 text-xs text-slate-500">{text('رقم السجل:', 'Record ID:')} <span dir="ltr" className="font-mono">{record.id.slice(0, 8).toUpperCase()}</span></p></div></div><div className="flex items-center gap-2"><QAStatusBadge status={record.status} />{canCorrect && <button type="button" onClick={() => setEditing((value) => !value)} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-3 text-xs font-bold text-slate-700 hover:bg-slate-50"><Pencil size={14} aria-hidden="true" />{editing ? text('إغلاق التصحيح', 'Cancel edit') : text('تصحيح السجل', 'Correct record')}</button>}</div></div>
        {editing && <div className="mt-4 rounded-xl border border-teal-100 bg-teal-50/40 p-4"><h3 className="mb-3 text-sm font-bold text-[#173b50]">{text('تصحيح سجل ضمان الجودة', 'Correct quality assurance record')}</h3><QARecordForm key={record.id} record={record} onSaved={(saved) => { setRecord(saved); setEditing(false); setNoticeKey('updated'); retry() }} /></div>}
        <dl className="mt-4 grid gap-x-5 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
          <Field label={text('الجهاز', 'Device')}><Link className="text-teal-800 underline underline-offset-2" to={`/devices/${encodeURIComponent(record.device.id)}`}>{displayDeviceName(record.device.name, language)}</Link></Field>
          <Field label={text('رمز الجهاز', 'Device code')}><span dir="ltr" className="font-mono">{record.device.device_code}</span></Field>
          <Field label={text('القسم', 'Department')}>{record.device.department_name ? displayDepartmentName(record.device.department_name, language) : notSpecified}</Field>
          <Field label={text('نوع السجل', 'Record type')}>{getQATypeLabel(record.record_type, language)}</Field>
          <Field label={text('تاريخ الفحص', 'Check date')}>{formatDate(record.performed_at, locale, notSpecified)}</Field>
          <Field label={text('موعد الفحص التالي', 'Next due date')}>{formatDate(record.next_due_date, locale, notSpecified)}</Field>
          <Field label={text('سجله', 'Recorded by')}>{displayDemoPersonName(record.performed_by.name, language)}</Field>
          <Field label={text('صفة المسجل', 'Recorder role')}>{displayRoleLabel(record.performed_by.role, language)}</Field>
          <Field label={text('تاريخ التسجيل', 'Created at')}>{formatDate(record.created_at, locale, notSpecified)}</Field>
          <Field label={text('آخر تعديل', 'Last updated')}>{formatDate(record.updated_at, locale, notSpecified)}</Field>
          <div className="sm:col-span-2 xl:col-span-3"><Field label={text('النتائج والملاحظات', 'Findings & notes')}>{record.findings || text('لا توجد نتائج أو ملاحظات مسجلة.', 'No findings or notes recorded.')}</Field></div>
        </dl>
        {record.device.is_archived && <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">{text('الجهاز مؤرشف؛ يمكن عرض السجل دون تصحيحه.', 'This device is archived; records are read-only.')}</p>}
        {record.status !== 'pending' && <p className="mt-4 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">{text('نتيجة الفحص نهائية حسب قواعد النظام. يمكن للمصرح لهم تصحيح النتائج والتواريخ فقط.', 'Check status is final by system rules. Authorized users can only correct findings and dates.')}</p>}
      </section>
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5"><div className="mb-4"><h2 className="font-extrabold text-[#173b50]">{text('سجلات فحوصات الجهاز', 'Device QA history')}</h2><p className="mt-1 text-xs text-slate-500">{text('سجلات الجودة الأخرى المرتبطة بالجهاز، من الأحدث إلى الأقدم.', 'Other QA records linked to this device, newest first.')}</p></div><ul className="space-y-2">{history?.items.filter((item) => item.id !== record.id).map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-100 p-3"><div className="flex min-w-0 flex-wrap items-center gap-2"><span className="text-sm font-semibold text-slate-700">{getQATypeLabel(item.record_type, language)}</span><QAStatusBadge status={item.status} /><span className="text-xs text-slate-500">{formatDate(item.performed_at, locale, notSpecified)}</span></div><Link to={`/quality-assurance/records/${encodeURIComponent(item.id)}`} className="text-xs font-bold text-teal-800 underline">{text('عرض السجل', 'View record')}</Link></li>)}</ul>{history && history.total <= 1 && <p className="rounded-lg border border-dashed border-slate-200 px-4 py-6 text-center text-sm text-slate-500">{text('لا توجد سجلات أخرى لهذا الجهاز.', 'No other records for this device.')}</p>}</section>
    </>}
  </main>
}
