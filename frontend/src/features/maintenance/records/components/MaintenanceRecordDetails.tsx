import { Link } from 'react-router-dom'
import { CompanyLogo } from '../../../contracts/components/bits'
import { companyName } from '../../../contracts/labels'
import { Money, PartPhoto } from '../../../inventory/components/bits'
import PartPicker from '../../../inventory/components/PartPicker'
import { formatMoney } from '../../../../utils/format'
import ReportButton from '../../../../components/ui/ReportButton'
import LoadingState from '../../../../components/ui/loading-state'
import { useState } from 'react'
import { CalendarDays, ClipboardList, Ticket, Wrench, X } from 'lucide-react'

import type { MaintenancePartStock, MaintenanceRecordResponse } from '../../../../types/maintenance.types'
import { useAuth } from '../../../auth/context/AuthContext'
import EntityAttachmentsSection from '../../../attachments/components/EntityAttachmentsSection'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../../locales/direction.utils'
import {
  displayDemoMaintenanceText,
  displayDemoPersonName,
  displayDepartmentName,
  displayDeviceName,
  displayMaintenanceType,
  displayPart,
  displayPartUnitWithQuantity,
  displayRoleLabel,
} from '../../../../locales/displayLabels'

interface MaintenanceRecordDetailsProps {
  record: MaintenanceRecordResponse | null
  loading: boolean
  error: string | null
  canCorrect: boolean
  canAddParts?: boolean
  canCorrectParts?: boolean
  partStock?: MaintenancePartStock[]
  partStockLoading?: boolean
  partStockError?: string | null
  onRetryPartStock?: () => void
  onAddPart?: (partId: string, quantity: number) => Promise<void>
  onUpdatePart?: (partId: string, quantity: number) => Promise<void>
  onRemovePart?: (partId: string) => Promise<void>
  onRetry?: () => void
  onClose: () => void
  onEdit: (record: MaintenanceRecordResponse) => void
}

function MaintenanceRecordDetails({ record, loading, error, canCorrect, canAddParts = false, canCorrectParts = false, partStock = [], partStockLoading = false, partStockError = null, onRetryPartStock, onAddPart, onUpdatePart, onRemovePart, onRetry, onClose, onEdit }: MaintenanceRecordDetailsProps) {
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)
  const locale = getLanguageLocale(language)

  const [partId, setPartId] = useState('')
  const [partQuantity, setPartQuantity] = useState('1')
  const [partBusy, setPartBusy] = useState(false)
  const [partError, setPartError] = useState<string | null>(null)
  const [partSuccess, setPartSuccess] = useState<string | null>(null)
  const [partQuantities, setPartQuantities] = useState<Record<string, string>>({})
  const { user } = useAuth()
  const canUploadBinaryAttachment = Boolean(
    user &&
    record &&
    (!record.device.is_archived || user.role === 'admin') &&
    (user.role === 'admin' ||
      user.role === 'biomedical_engineer' ||
      (user.role === 'technician' && record.performed_by.id === user.id)),
  )

  function formatDate(value: string) {
    return new Date(value).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })
  }

  const showsCost = record?.prices_hidden === false

  async function performPartAction(action: () => Promise<void>, success: string) {
    if (partBusy) return
    setPartBusy(true)
    setPartError(null)
    setPartSuccess(null)
    try {
      await action()
      setPartSuccess(success)
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : ''
      if (message.includes('Insufficient stock')) setPartError(text('الكمية المطلوبة أكبر من المخزون المتاح.', 'Requested quantity exceeds available stock.'))
      else if (message.includes('Only')) setPartError(text('لا تملك الصلاحية اللازمة لتعديل قطع الغيار.', 'You do not have permission to modify spare parts.'))
      else if (message.includes('not stock') || message.includes('does not stock')) setPartError(text('هذه القطعة غير مسجلة ضمن مخزون المؤسسة.', 'This part is not stocked by the hospital.'))
      else if (message.includes('ticket') || message.includes('Ticket')) setPartError(text('تعذر تعديل القطع بسبب قيود التذكرة المرتبطة.', 'Could not modify parts due to linked ticket constraints.'))
      else setPartError(text('تعذر تحديث قطع الغيار. تحقق من البيانات ثم أعد المحاولة.', 'Could not update spare parts. Check the data and try again.'))
    } finally {
      setPartBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/40 p-0 sm:items-center sm:p-5" dir={direction} onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section role="dialog" aria-modal="true" aria-labelledby="record-details-title" className="max-h-[92dvh] w-full overflow-y-auto rounded-t-2xl bg-white shadow-xl sm:max-w-2xl sm:rounded-2xl">
        <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-slate-100 bg-white px-5 py-4 sm:px-6">
          <div>
            <p className="text-xs font-semibold text-[#0e7560]">{text('سجل صيانة', 'Maintenance record')}</p>
            <h2 id="record-details-title" className="mt-1 text-lg font-bold text-[#173b50]">{text('تفاصيل الصيانة المنفذة', 'Maintenance execution details')}</h2>
          </div>
          <button type="button" onClick={onClose} aria-label={text('إغلاق التفاصيل', 'Close details')} className="grid h-9 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><X size={18} aria-hidden="true" /></button>
        </div>

        {loading ? (
          <LoadingState label={text('جارٍ تحميل التفاصيل...', 'Loading details...')} />
        ) : error ? (
          <div className="m-5 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700"><p role="alert">{text('تعذر تحميل تفاصيل السجل.', 'Could not load record details.')}</p>{onRetry && <button type="button" onClick={onRetry} className="mt-2 font-semibold text-rose-800 underline">{t('retry')}</button>}</div>
        ) : record ? (
          <div className="space-y-5 p-5 sm:p-6">
            <div className="grid gap-3 sm:grid-cols-2">
              <Detail label={t('deviceColumn')} value={`${displayDeviceName(record.device.name, language)} · ${record.device.device_code}`} />
              <Detail label={t('departmentColumn')} value={displayDepartmentName(record.device.department_name, language)} />
              <Detail label={t('maintenanceTypeColumn')} value={displayMaintenanceType(record.maintenance_type.name, language)} />
              <Detail label={text('منفذ الصيانة', 'Performed by')} value={`${displayDemoPersonName(record.performed_by.name, language)} · ${displayRoleLabel(record.performed_by.role, language)}`} />
              <Detail label={text('تاريخ التنفيذ', 'Execution date')} value={formatDate(record.performed_at)} icon={<CalendarDays size={16} aria-hidden="true" />} />
              <Detail label={text('مرجع الجدول', 'Schedule reference')} value={record.schedule_id ?? text('غير مرتبط بجدول', 'Not linked to a schedule')} icon={<ClipboardList size={16} aria-hidden="true" />} />
            </div>

            {record.company && <section className="flex flex-wrap items-center gap-3 rounded-lg border border-teal-200 p-3 text-sm"><CompanyLogo company={record.company} size="h-12 w-16" /><div className="min-w-0"><p className="text-xs text-slate-500">{text('نفّذت العمل شركة الصيانة', 'Work done by the maintenance company')}</p><p className="font-bold text-[#173b50]">{companyName(record.company, language)}{record.external_technician && ` · ${record.external_technician}`}</p>{record.contract && <Link to={`/maintenance/contracts/${record.contract.id}`} className="font-semibold text-teal-800 hover:underline"><span dir="auto">{record.contract.title}</span> <span dir="ltr">({record.contract.contract_number})</span></Link>}</div></section>}

            <RecordText label={text('العمل المنفذ', 'Work performed')} value={displayDemoMaintenanceText(record.description, language)} emptyLabel={text('غير مسجل', 'Not recorded')} />

            <EntityAttachmentsSection
              parentType="maintenance_record"
              parentId={record.id}
              canUpload={canUploadBinaryAttachment}
              title={text('ملفات مرفقات سجل الصيانة', 'Maintenance record attachments')}
            />

            <section>
              <div className="mb-2 flex items-center gap-2">
                <Wrench size={16} className="text-[#0e7560]" aria-hidden="true" />
                <h3 className="text-sm font-bold text-[#173b50]">{text('قطع الغيار المستخدمة', 'Spare parts used')}</h3>
              </div>
              {record.parts.length === 0 ? (
                <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-500">{text('لا توجد قطع غيار مسجلة لهذا العمل.', 'No spare parts recorded for this work.')}</p>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="w-full min-w-[420px] text-start text-sm">
                    <thead className="bg-[#e8f8f6] text-xs text-[#173b50]"><tr><th className="px-3 py-2.5 font-semibold">{text('القطعة', 'Part')}</th><th className="px-3 py-2.5 font-semibold">{text('رقم القطعة', 'Part number')}</th><th className="px-3 py-2.5 font-semibold">{text('الكمية', 'Quantity')}</th>{showsCost && <><th className="px-3 py-2.5 font-semibold">{text('تكلفة الوحدة', 'Unit cost')}</th><th className="px-3 py-2.5 font-semibold">{text('التكلفة', 'Cost')}</th></>}</tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {record.parts.map((part) => <tr key={part.id}><td className="px-3 py-2.5 font-medium text-slate-700"><span className="flex items-center gap-2"><PartPhoto part={part.part} size="h-9 w-9" />{displayPart(part.part, language)}</span></td><td dir="ltr" className="px-3 py-2.5 text-end text-slate-600">{part.part.part_number}</td><td className="px-3 py-2.5 text-slate-600">{part.quantity} {displayPartUnitWithQuantity(part.quantity, part.part.unit, language)}</td>{showsCost && <><td className="px-3 py-2.5 text-slate-600"><Money value={part.unit_cost} /></td><td className="px-3 py-2.5 font-semibold text-slate-800"><Money value={part.cost} /></td></>}</tr>)}
                    </tbody>
                    {showsCost && <tfoot className="border-t border-slate-200 bg-slate-50 font-bold text-[#173b50]"><tr><td colSpan={4} className="px-3 py-2.5">{text('إجمالي تكلفة القطع', 'Total parts cost')}{Boolean(record.parts_without_price) && <span className="block text-xs font-normal text-slate-500">{text(`${record.parts_without_price} بدون سعر وغير داخلة في الإجمالي`, `${record.parts_without_price} without a price, not included`)}</span>}</td><td className="px-3 py-2.5">{formatMoney(record.parts_cost, 'EGP', language)}</td></tr></tfoot>}
                  </table>
                </div>
              )}
              {canCorrectParts && record.parts.length > 0 && <div className="mt-3 space-y-2">
                {record.parts.map((part) => {
                  const partName = displayPart(part.part, language)
                  return (
                    <div key={part.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-100 p-2">
                      <span className="min-w-32 flex-1 text-xs text-slate-600">{partName} · {text('الحالي', 'Current')} {part.quantity}</span>
                      <input aria-label={text(`الكمية الجديدة لـ ${partName}`, `New quantity for ${partName}`)} type="number" min="1" max="100000" value={partQuantities[part.part.id] ?? String(part.quantity)} onChange={(event) => setPartQuantities((current) => ({ ...current, [part.part.id]: event.target.value }))} className="h-9 w-24 rounded-lg border border-slate-200 px-2 text-sm" />
                      <button type="button" disabled={partBusy || !onUpdatePart} onClick={() => { if (onUpdatePart) void performPartAction(() => onUpdatePart(part.part.id, Number(partQuantities[part.part.id] ?? part.quantity)), text('تم تحديث كمية القطعة.', 'Part quantity updated.')) }} className="h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-700 disabled:opacity-70">{text('تحديث', 'Update')}</button>
                      <button type="button" disabled={partBusy || !onRemovePart} onClick={() => { if (onRemovePart) void performPartAction(() => onRemovePart(part.part.id), text('تمت إزالة القطعة وإرجاعها للمخزون.', 'Part removed and returned to stock.')) }} className="h-9 rounded-lg border border-rose-200 px-3 text-xs font-semibold text-rose-700 disabled:opacity-70">{text('إزالة', 'Remove')}</button>
                    </div>
                  )
                })}
              </div>}
              {canAddParts && partStockLoading && <p role="status" className="mt-3 text-xs text-slate-500">{text('جارٍ تحميل المخزون المتاح...', 'Loading available stock...')}</p>}
              {canAddParts && !partStockLoading && partStockError && <div role="alert" className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800"><span>{partStockError}</span><button type="button" onClick={onRetryPartStock} className="font-bold underline">{t('retry')}</button></div>}
              {canAddParts && !partStockLoading && !partStockError && partStock.length === 0 && <p className="mt-3 text-xs text-slate-500">{text('لا توجد قطع مسجلة في مخزون هذا المستشفى.', 'No spare parts are registered in this hospital’s inventory.')}</p>}
              {canAddParts && !partStockLoading && !partStockError && partStock.length > 0 && <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3" onSubmit={(event) => { event.preventDefault(); if (!partId || !onAddPart) return; void performPartAction(() => onAddPart(partId, Number(partQuantity)), text('تمت إضافة القطعة إلى سجل الصيانة.', 'Part added to the maintenance record.')).then(() => setPartId('')) }}>
                <div className="w-full"><PartPicker stock={partStock.filter((stock) => !record.parts.some((part) => part.part.id === stock.part.id))} value={partId} onChange={setPartId} disabled={partBusy} /></div>
                <label className="text-xs font-semibold text-slate-600">{text('الكمية', 'Quantity')}<input required type="number" min="1" max="100000" value={partQuantity} onChange={(event) => setPartQuantity(event.target.value)} className="mt-1 block h-9 w-24 rounded-lg border border-slate-200 px-2 text-sm" /></label>
                <button type="submit" disabled={partBusy || !partId} className="h-9 rounded-lg bg-[#117d64] px-3 text-xs font-semibold text-white disabled:opacity-70">{text('إضافة قطعة', 'Add part')}</button>
              </form>}
              {partError && <p role="alert" className="mt-2 rounded-lg bg-rose-50 p-2 text-xs text-rose-700">{partError}</p>}
              {partSuccess && <p role="status" className="mt-2 rounded-lg bg-emerald-50 p-2 text-xs text-emerald-700">{partSuccess}</p>}
            </section>

            <section className="rounded-lg border border-slate-200 px-3 py-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-[#173b50]"><Ticket size={16} className="text-[#0e7560]" aria-hidden="true" />{text('التذكرة المرتبطة', 'Linked ticket')}</div>
              <p className="mt-1 text-sm text-slate-600">{record.ticket_number ?? (record.ticket_id ? text(`معرّف التذكرة: ${record.ticket_id}`, `Ticket ID: ${record.ticket_id}`) : text('لا توجد تذكرة مرتبطة.', 'No linked ticket.'))}</p>
            </section>

            <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-between">
              {canCorrect ? <button type="button" onClick={() => onEdit(record)} className="h-10 rounded-lg bg-[#117d64] px-4 text-sm font-semibold text-white transition hover:bg-[#0e7560]">{text('تعديل السجل', 'Edit record')}</button> : <span />}
              <ReportButton type="maintenance_record" title={text('تقرير صيانة', 'Maintenance service report')} filters={{ record_id: record.id }} />
              <button type="button" onClick={onClose} className="h-10 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50">{text('إغلاق', 'Close')}</button>
            </div>
          </div>
        ) : null}
      </section>
    </div>
  )
}

function Detail({ label, value, icon }: { label: string; value: string; icon?: React.ReactNode }) {
  return <div className="min-w-0 rounded-lg border border-slate-100 bg-slate-50/70 p-3"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 flex items-center gap-1.5 break-words text-sm font-semibold text-slate-800">{icon}{value}</p></div>
}

function RecordText({ label, value, emptyLabel }: { label: string; value: string | null; emptyLabel: string }) {
  return <section>
    <h3 className="mb-2 text-sm font-bold text-[#173b50]">{label}</h3>
    <p className="whitespace-pre-wrap rounded-lg border border-slate-100 bg-slate-50 p-3 text-sm leading-6 text-slate-700">{value?.trim() || emptyLabel}</p>
  </section>
}

export default MaintenanceRecordDetails
