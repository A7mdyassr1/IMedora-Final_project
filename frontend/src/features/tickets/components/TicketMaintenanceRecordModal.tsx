import { useEffect, useState, type FormEvent } from 'react'
import { LoaderCircle, RotateCw, X } from 'lucide-react'

import { maintenanceService } from '../../../services/maintenance.service'
import type { TicketDetail } from '../../../types/ticket.types'
import type { MaintenanceCallerContext, MaintenanceRecordCreate, MaintenanceRecordResponse, MaintenanceTypeResponse } from '../../../types/maintenance.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayDeviceName, displayMaintenanceType } from '../../../locales/displayLabels'
import type { Language } from '../../../locales/translations'
import { CompanyVisitFields, type CompanyVisit } from '../../contracts/components/Coverage'
import { visitInput } from '../../contracts/visit'
import { ApiError } from '../../../services/apiClient'
import { apiErrorText } from '../../../locales/apiErrors'

interface TicketMaintenanceRecordModalProps {
  ticket: TicketDetail
  caller: MaintenanceCallerContext
  onClose: () => void
  onCreated: (record: MaintenanceRecordResponse) => void
}

const inputClass = 'mt-1.5 min-h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10 disabled:bg-slate-50 disabled:text-slate-500'

function localizedError(reason: unknown, language: Language): string {
  const isEn = language === 'en'
  const message = reason instanceof Error ? reason.message : ''
  if (reason instanceof ApiError && /contract|visit|company|external/i.test(message)) return apiErrorText(reason, language)
  if (message.includes('ticket does not exist') || message.includes('another device')) {
    return isEn ? 'Could not link the maintenance record to this device and ticket.' : 'تعذر ربط سجل الصيانة بهذا الجهاز والبلاغ.'
  }
  if (message.includes('Deleted tickets')) {
    return isEn ? 'Cannot add a maintenance record to a deleted ticket.' : 'لا يمكن إضافة سجل صيانة إلى بلاغ محذوف.'
  }
  if (message.includes('Closed or cancelled')) {
    return isEn ? 'Cannot add a maintenance record to a closed or cancelled ticket.' : 'لا يمكن إضافة سجل صيانة إلى بلاغ مغلق أو ملغي.'
  }
  if (message.includes('Only the ticket')) {
    return isEn ? 'Only the assigned technician, biomedical engineer, or system administrator can record maintenance work.' : 'يقتصر تسجيل العمل على الفني المسند إليه البلاغ أو مهندس المستشفى أو مدير النظام.'
  }
  if (message.includes('Archived devices')) {
    return isEn ? 'Cannot add a maintenance record to an archived device.' : 'لا يمكن إضافة سجل صيانة إلى جهاز مؤرشف.'
  }
  if (message.includes('Device not found')) {
    return isEn ? 'The device is unavailable or you do not have permission to record maintenance for it.' : 'الجهاز غير متاح أو لا تملك صلاحية تسجيل الصيانة عليه.'
  }
  if (message.includes('maintenance type')) {
    return isEn ? 'The selected maintenance type is unavailable. Refresh the list and try again.' : 'نوع الصيانة المحدد غير متاح. حدّث القائمة ثم حاول مجددًا.'
  }
  if (message.includes('description')) {
    return isEn ? 'Enter a description of the work performed within 4000 characters.' : 'أدخل وصفًا للعمل المنفذ لا يتجاوز 4000 حرف.'
  }
  if (message.includes('future')) {
    return isEn ? 'The execution date cannot be in the future.' : 'لا يمكن أن يكون تاريخ التنفيذ في المستقبل.'
  }
  if (message.includes('ticket')) {
    return isEn ? 'Could not find the ticket or you do not have permission to record work on it.' : 'تعذر العثور على البلاغ أو لا تملك صلاحية تسجيل العمل عليه.'
  }
  if (message.includes('available')) {
    return isEn ? 'You do not have permission to record maintenance work.' : 'لا تملك الصلاحية اللازمة لتسجيل أعمال الصيانة.'
  }
  return isEn ? 'Could not save maintenance record. Check the details and permissions and try again.' : 'تعذر حفظ سجل الصيانة. تحقق من البيانات والصلاحية ثم حاول مجددًا.'
}

export default function TicketMaintenanceRecordModal({ ticket, caller, onClose, onCreated }: TicketMaintenanceRecordModalProps) {
  const { language, text } = useLanguage()
  const [typeResult, setTypeResult] = useState<{ key: string; types: MaintenanceTypeResponse[]; error: boolean } | null>(null)
  const [retryKey, setRetryKey] = useState(0)
  const typeRequestKey = `${caller.user_id}:${caller.hospital_id}:${caller.role}:${retryKey}`
  const types = typeResult?.key === typeRequestKey ? typeResult.types : []
  const typesLoading = typeResult?.key !== typeRequestKey
  const typesError = typeResult?.key === typeRequestKey && typeResult.error
  const [typeId, setTypeId] = useState('')
  const [description, setDescription] = useState('')
  const [visit, setVisit] = useState<CompanyVisit>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    maintenanceService.listTypes(caller)
      .then((items) => { if (active) setTypeResult({ key: typeRequestKey, types: items, error: false }) })
      .catch(() => { if (active) setTypeResult({ key: typeRequestKey, types: [], error: true }) })
    return () => { active = false }
  }, [caller, typeRequestKey])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const normalizedDescription = description.trim()
    if (saving) return
    if (!typeId) {
      setError(text('اختر نوع الصيانة.', 'Select a maintenance type.'))
      return
    }
    if (!normalizedDescription) {
      setError(text('أدخل وصف العمل المنفذ.', 'Enter a description of the work performed.'))
      return
    }
    if (!ticket.id || !ticket.device.id) {
      setError(text('بيانات البلاغ أو الجهاز غير متاحة.', 'Ticket or device information is unavailable.'))
      return
    }

    const input: MaintenanceRecordCreate = {
      device_id: ticket.device.id,
      maintenance_type_id: typeId,
      description: normalizedDescription,
      ticket_id: ticket.id,
      ...visitInput(visit),
    }
    setSaving(true)
    setError(null)
    try {
      const record = await maintenanceService.createRecord(input, caller)
      onCreated(record)
    } catch (reason) {
      setError(localizedError(reason, language))
    } finally {
      setSaving(false)
    }
  }

  return <div dir={getLanguageDirection(language)} className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/40 p-0 sm:items-center sm:p-5" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) onClose() }}>
    <section role="dialog" aria-modal="true" aria-labelledby="ticket-maintenance-title" className="max-h-[92dvh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-xl sm:rounded-2xl sm:p-6">
      <div className="mb-5 flex items-start justify-between gap-4">
        <div>
          <h2 id="ticket-maintenance-title" className="text-lg font-extrabold text-[#173b50]">{text('إنشاء سجل صيانة', 'Create maintenance record')}</h2>
          <p className="mt-1 text-sm text-slate-500">{text('أدخل نوع الصيانة ووصف العمل المنفذ لهذا البلاغ.', 'Enter the maintenance type and description of work performed for this ticket.')}</p>
        </div>
        <button type="button" onClick={onClose} disabled={saving} aria-label={text('إغلاق النموذج', 'Close form')} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-slate-100 disabled:opacity-70"><X size={18} aria-hidden="true" /></button>
      </div>

      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-lg bg-slate-50 p-3"><p className="text-xs text-slate-500">{text('رقم البلاغ', 'Ticket number')}</p><p dir="ltr" className="mt-1 text-sm font-bold text-slate-700">{ticket.number}</p></div>
          <div className="rounded-lg bg-slate-50 p-3"><p className="text-xs text-slate-500">{text('الجهاز المرتبط', 'Linked device')}</p><p className="mt-1 break-words text-sm font-bold text-slate-700">{displayDeviceName(ticket.device.name, language)} · <span dir="ltr" className="inline-block">{ticket.device.device_code}</span></p></div>
        </div>

        <label className="block text-sm font-semibold text-slate-700">{text('نوع الصيانة', 'Maintenance type')}
          <select required value={typeId} onChange={(event) => { setTypeId(event.target.value); setError(null) }} disabled={typesLoading || typesError || types.length === 0 || saving} className={inputClass}>
            <option value="">{text('اختر نوع الصيانة', 'Select maintenance type')}</option>
            {types.map((type) => <option key={type.id} value={type.id}>{displayMaintenanceType(type.name, language)}</option>)}
          </select>
        </label>

        {typesLoading && <p role="status" className="text-sm text-slate-500">{text('جارٍ تحميل أنواع الصيانة...', 'Loading maintenance types...')}</p>}
        {!typesLoading && typesError && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800"><p>{text('تعذر تحميل أنواع الصيانة.', 'Could not load maintenance types.')}</p><button type="button" onClick={() => setRetryKey((key) => key + 1)} className="mt-2 inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} aria-hidden="true" />{text('إعادة المحاولة', 'Retry')}</button></div>}
        {!typesLoading && !typesError && types.length === 0 && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">{text('لا توجد أنواع صيانة متاحة لإنشاء السجل.', 'No maintenance types are available to create a record.')}</p>}

        <label className="block text-sm font-semibold text-slate-700">{text('وصف العمل المنفذ', 'Description of work performed')}
          <textarea required maxLength={4000} rows={5} value={description} onChange={(event) => { setDescription(event.target.value); setError(null) }} disabled={saving} placeholder={text('اكتب ملخص الفحص أو الإصلاح المنفذ', 'Write a summary of the inspection or repair performed')} className="mt-1.5 w-full resize-y rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm leading-6 text-slate-700 outline-none transition focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10 disabled:bg-slate-50" />
          <span className="mt-1 block text-end text-xs text-slate-400">{description.length} / 4000</span>
        </label>

        <CompanyVisitFields deviceId={ticket.device.id} value={visit} onChange={setVisit} disabled={saving} />

        <p className="rounded-lg bg-sky-50 px-3 py-2 text-xs leading-5 text-sky-900">{text('سيُسجّل المستخدم الحالي بصفته منفذ العمل، وسيُربط السجل بالبلاغ والجهاز المعروضين.', 'The current user will be recorded as the technician who performed the work, and the record will be linked to the ticket and device shown.')}</p>
        {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">{error}</p>}

        <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row">
          <button type="submit" disabled={saving || typesLoading || typesError || !types.length || !typeId || !description.trim()} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-5 text-sm font-semibold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70">
            {saving && <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />}{saving ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ سجل الصيانة', 'Save maintenance record')}
          </button>
          <button type="button" onClick={onClose} disabled={saving} className="min-h-10 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 transition hover:bg-slate-50 disabled:opacity-70">{text('إلغاء', 'Cancel')}</button>
        </div>
      </form>
    </section>
  </div>
}
