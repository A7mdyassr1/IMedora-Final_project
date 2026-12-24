import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ClipboardCheck,
  Computer,
  Download,
  Eye,
  FileText,
  Image as ImageIcon,
  LoaderCircle,
  Paperclip,
  RotateCw,
  Search,
  Trash2,
  Upload,
  Wrench,
} from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import { attachmentService } from '../../../services/attachment.service'
import {
  ENTITY_ATTACHMENT_MAX_COUNT,
  TICKET_ATTACHMENT_MAX_COUNT,
  type AttachmentParentType,
  type AttachmentRecord,
} from '../../../types/attachment.types'
import { canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import type { Language } from '../../../locales/translations'
import { displayDemoPersonName, displayDeviceName, formatLocalizedFileSize } from '../../../locales/displayLabels'
import AttachmentPreviewModal from '../components/AttachmentPreviewModal'
import { useAttachmentParents, useAttachments } from '../hooks/useAttachments'

function getParentTypeLabel(parentType: AttachmentParentType, language: Language): string {
  const ar: Record<AttachmentParentType, string> = {
    device: 'جهاز طبي',
    maintenance_record: 'سجل صيانة',
    ticket: 'بلاغ صيانة',
  }
  const en: Record<AttachmentParentType, string> = {
    device: 'Medical device',
    maintenance_record: 'Maintenance record',
    ticket: 'Maintenance ticket',
  }
  return language === 'en' ? en[parentType] : ar[parentType]
}

function formatDate(value: string, locale: string, fallback: string): string {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return fallback
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(date)
}

function translateUploadError(error: unknown, language: Language): string {
  const isEn = language === 'en'
  const message = error instanceof Error ? error.message : ''
  if (message.includes('at most 3')) return isEn ? 'You can attach up to 3 images per ticket.' : 'يمكن إرفاق ٣ صور كحد أقصى للبلاغ.'
  if (message.includes('at most 20')) return isEn ? 'Maximum limit of 20 attachments reached for this item.' : 'تم الوصول للحد الأقصى (٢٠ مرفقًا) لهذا العنصر.'
  if (message.includes('5 MB')) return isEn ? 'Ticket images must not exceed 5 MB.' : 'يجب ألا يتجاوز حجم صورة البلاغ ٥ ميغابايت.'
  if (message.includes('Only JPEG and PNG')) return isEn ? 'Only JPEG or PNG images are allowed for tickets.' : 'يسمح بإرفاق صور JPEG أو PNG فقط للبلاغات.'
  if (message.includes('PDF, JPEG, and PNG')) return isEn ? 'Only PDF files or JPEG/PNG images are allowed.' : 'يسمح برفع ملفات PDF أو صور JPEG أو PNG فقط.'
  if (message.includes('department is required')) return isEn ? 'Your account must belong to a department to upload ticket images.' : 'لا يمكن رفع صور البلاغات لأن حسابك غير مرتبط بقسم.'
  if (message.includes('Closed or cancelled')) return isEn ? 'Cannot upload attachments to a closed or cancelled ticket.' : 'لا يمكن رفع مرفقات لبلاغ مغلق أو ملغى.'
  if (message.includes('not allowed')) return isEn ? 'You do not have permission to upload attachments for this item.' : 'لا تملك صلاحية رفع مرفقات لهذا العنصر.'
  if (message.includes('non-empty')) return isEn ? 'The selected file is empty.' : 'الملف المختار فارغ.'
  if (message.includes('invalid') || message.includes('valid JPEG')) return isEn ? 'The selected file is invalid or does not match the allowed format.' : 'الملف المختار غير صالح أو لا يطابق الصيغة المحددة.'
  return isEn ? 'Could not upload attachment. Please try again.' : 'تعذر رفع المرفق. يرجى المحاولة مرة أخرى.'
}

function displayParentLabel(item: AttachmentRecord, language: Language): string {
  if (language === 'ar') return item.parent_label
  if (item.parent_type === 'maintenance_record') {
    const devMatch = item.parent_label.match(/^صيانة\s+(.+)$/)
    if (devMatch) return `Maintenance: ${displayDeviceName(devMatch[1], 'en')}`
  }
  return displayDeviceName(item.parent_label, 'en')
}

export default function AttachmentsPage() {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const [filterParentType, setFilterParentType] = useState<AttachmentParentType | 'all'>('all')
  const [filterMimeType, setFilterMimeType] = useState<string>('all')
  const [search, setSearch] = useState('')

  const [uploadParentType, setUploadParentType] = useState<AttachmentParentType>('device')
  const [uploadParentId, setUploadParentId] = useState('')
  const [uploading, setUploading] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  const [previewTarget, setPreviewTarget] = useState<AttachmentRecord | null>(null)
  const [previewBlob, setPreviewBlob] = useState<Blob | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [parentReloadToken, setParentReloadToken] = useState(0)

  const { caller, items, total, loading, error, reload } = useAttachments({
    parent_type: filterParentType,
    mime_type: filterMimeType,
    q: search,
    page_size: 100,
  })

  const allowMaintenance = Boolean(caller && canReadMaintenance(caller.role))
  const effectiveUploadParentType: AttachmentParentType =
    !allowMaintenance && uploadParentType === 'maintenance_record' ? 'device' : uploadParentType

  const {
    options: parentOptions,
    loading: parentsLoading,
    error: parentsError,
    retry: retryParents,
  } = useAttachmentParents(effectiveUploadParentType, parentReloadToken)

  const writableParents = useMemo(
    () => parentOptions.filter((option) => option.can_upload),
    [parentOptions],
  )
  const selectedParent = useMemo(
    () => writableParents.find((option) => option.parent_id === uploadParentId) ?? null,
    [writableParents, uploadParentId],
  )

  const counts = useMemo(
    () => ({
      all: total,
      device: items.filter((item) => item.parent_type === 'device').length,
      maintenance_record: items.filter((item) => item.parent_type === 'maintenance_record').length,
      ticket: items.filter((item) => item.parent_type === 'ticket').length,
    }),
    [items, total],
  )

  const acceptTypes =
    effectiveUploadParentType === 'ticket'
      ? 'image/jpeg,image/png'
      : 'application/pdf,image/jpeg,image/png'

  async function handleUploadFiles(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? [])
    event.currentTarget.value = ''
    if (!caller || !selectedParent || !files.length || uploading) return

    const maxCount =
      effectiveUploadParentType === 'ticket' ? TICKET_ATTACHMENT_MAX_COUNT : ENTITY_ATTACHMENT_MAX_COUNT
    if (selectedParent.current_count + files.length > maxCount) {
      setFeedback({
        type: 'error',
        message: text(
          `يتجاوز عدد الملفات الحد الأقصى المسموح (${maxCount}).`,
          `The number of files exceeds the allowed limit (${maxCount}).`,
        ),
      })
      return
    }

    setUploading(true)
    setFeedback(null)
    try {
      for (const file of files) {
        await attachmentService.uploadAttachment(
          {
            parent_type: effectiveUploadParentType,
            parent_id: selectedParent.parent_id,
            file,
          },
          caller,
        )
      }
      setFeedback({ type: 'success', message: text('تم رفع المرفقات وحفظها بنجاح.', 'Attachments uploaded and saved successfully.') })
      reload()
      setParentReloadToken((token) => token + 1)
    } catch (reason) {
      setFeedback({ type: 'error', message: translateUploadError(reason, language) })
    } finally {
      setUploading(false)
    }
  }

  async function openPreview(item: AttachmentRecord) {
    if (!caller) return
    setPreviewTarget(item)
    setPreviewBlob(null)
    setPreviewError(null)
    setPreviewLoading(true)
    try {
      const blob = await attachmentService.getAttachmentBlob(item.id, item.parent_type, caller)
      setPreviewBlob(blob)
    } catch {
      setPreviewError(text('تعذر تحميل المرفق أو لا تملك صلاحية عرضه.', 'Could not load attachment or you do not have permission to view it.'))
    } finally {
      setPreviewLoading(false)
    }
  }

  async function handleDownload(item: AttachmentRecord) {
    if (!caller) return
    try {
      const blob = await attachmentService.getAttachmentBlob(item.id, item.parent_type, caller)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = item.file_name
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      setFeedback({ type: 'error', message: text('تعذر تحميل المرفق الآن.', 'Could not download attachment right now.') })
    }
  }

  async function handleDelete(item: AttachmentRecord) {
    if (!caller || deletingId || !item.can_delete) return
    setDeletingId(item.id)
    setFeedback(null)
    try {
      await attachmentService.deleteAttachment(item.id, caller)
      setFeedback({ type: 'success', message: text('تم حذف المرفق بنجاح.', 'Attachment deleted successfully.') })
      reload()
      setParentReloadToken((token) => token + 1)
    } catch {
      setFeedback({ type: 'error', message: text('تعذر حذف المرفق أو لا تملك صلاحية حذفه.', 'Could not delete attachment or you do not have permission.') })
    } finally {
      setDeletingId(null)
    }
  }

  const inputClass =
    'h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100'

  return (
    <main
      dir={getLanguageDirection(language)}
      className="mx-auto flex min-h-full w-full max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6"
    >
      <PageHeader
        section={text('الجودة والمتابعة', 'Quality & compliance')}
        current={text('المرفقات', 'Attachments')}
        title={text('إدارة المرفقات', 'Attachments management')}
        description={text('مركز موحد لاستعراض ورفع ومعاينة مرفقات الأجهزة الطبية وسجلات الصيانة والبلاغات وفق صلاحياتك.', 'Central hub to browse, upload, and preview device, maintenance record, and ticket attachments within your permissions.')}
      />

      <section aria-label={text('ملخص المرفقات', 'Attachments summary')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <article className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-teal-50 text-teal-700">
            <Paperclip size={19} aria-hidden="true" />
          </span>
          <div>
            <p className="text-xs font-semibold text-slate-500">{text('المرفقات المعروضة', 'Shown attachments')}</p>
            <p className="mt-1 text-2xl font-extrabold tabular-nums text-[#173b50]">{loading ? '—' : counts.all}</p>
          </div>
        </article>

        <article className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-sky-50 text-sky-700">
            <Computer size={19} aria-hidden="true" />
          </span>
          <div>
            <p className="text-xs font-semibold text-slate-500">{text('مرفقات الأجهزة', 'Device attachments')}</p>
            <p className="mt-1 text-2xl font-extrabold tabular-nums text-[#173b50]">{loading ? '—' : counts.device}</p>
          </div>
        </article>

        {allowMaintenance && (
          <article className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-800">
              <Wrench size={19} aria-hidden="true" />
            </span>
            <div>
              <p className="text-xs font-semibold text-slate-500">{text('مرفقات الصيانة', 'Maintenance attachments')}</p>
              <p className="mt-1 text-2xl font-extrabold tabular-nums text-[#173b50]">
                {loading ? '—' : counts.maintenance_record}
              </p>
            </div>
          </article>
        )}

        <article className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-emerald-50 text-emerald-700">
            <ClipboardCheck size={19} aria-hidden="true" />
          </span>
          <div>
            <p className="text-xs font-semibold text-slate-500">{text('صور البلاغات', 'Ticket images')}</p>
            <p className="mt-1 text-2xl font-extrabold tabular-nums text-[#173b50]">{loading ? '—' : counts.ticket}</p>
          </div>
        </article>
      </section>

      <section
        aria-label={text('رفع مرفق جديد', 'Upload new attachment')}
        className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02] sm:p-5"
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
          <div>
            <h2 className="text-base font-extrabold text-[#173b50]">{text('رفع مرفق جديد', 'Upload new attachment')}</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              {text(
                'الأجهزة وسجلات الصيانة: PDF / JPEG / PNG حتى ٢٠ مرفقًا. البلاغات: JPEG / PNG حتى ٣ صور (٥ م.ب كحد أقصى للصورة).',
                'Devices & maintenance records: PDF / JPEG / PNG up to 20 files. Tickets: JPEG / PNG up to 3 images (5 MB max per image).',
              )}
            </p>
          </div>
        </div>

        <div className="grid gap-3 md:grid-cols-[200px_1fr_auto] md:items-end">
          <label className="min-w-0 text-xs font-bold text-slate-600">
            {text('نوع العنصر', 'Item type')}
            <select
              value={effectiveUploadParentType}
              onChange={(event) => {
                setUploadParentType(event.target.value as AttachmentParentType)
                setUploadParentId('')
                setFeedback(null)
              }}
              className={`${inputClass} mt-1`}
            >
              <option value="device">{getParentTypeLabel('device', language)}</option>
              {allowMaintenance && <option value="maintenance_record">{getParentTypeLabel('maintenance_record', language)}</option>}
              <option value="ticket">{getParentTypeLabel('ticket', language)}</option>
            </select>
          </label>

          <label className="min-w-0 text-xs font-bold text-slate-600">
            {text('العنصر المرتبط', 'Linked item')}
            <select
              value={uploadParentId}
              disabled={parentsLoading || writableParents.length === 0 || uploading}
              onChange={(event) => {
                setUploadParentId(event.target.value)
                setFeedback(null)
              }}
              className={`${inputClass} mt-1`}
            >
              <option value="">
                {parentsLoading
                  ? text('جارٍ التحميل...', 'Loading...')
                  : writableParents.length === 0
                    ? text('لا توجد عناصر متاحة للرفع ضمن صلاحياتك', 'No items available for upload in your scope')
                    : text('اختر العنصر المرتبط', 'Select linked item')}
              </option>
              {writableParents.map((option) => (
                <option key={option.parent_id} value={option.parent_id}>
                  {displayDeviceName(option.label, language)} ({option.current_count} / {option.max_count})
                </option>
              ))}
            </select>
          </label>

          <label
            className={`inline-flex h-10 items-center justify-center gap-2 rounded-lg px-4 text-xs font-bold text-white transition ${
              !selectedParent ||
              uploading ||
              selectedParent.current_count >= selectedParent.max_count
                ? 'cursor-not-allowed bg-slate-300'
                : 'cursor-pointer bg-[#149978] hover:bg-[#0e7560]'
            }`}
          >
            {uploading ? (
              <LoaderCircle size={15} className="animate-spin" aria-hidden="true" />
            ) : (
              <Upload size={15} aria-hidden="true" />
            )}
            <span>{uploading ? text('جارٍ الرفع...', 'Uploading...') : text('اختيار ورفع ملف', 'Choose & upload file')}</span>
            <input
              type="file"
              accept={acceptTypes}
              multiple
              disabled={
                !selectedParent ||
                uploading ||
                selectedParent.current_count >= selectedParent.max_count
              }
              onChange={(event) => void handleUploadFiles(event)}
              className="sr-only"
            />
          </label>
        </div>

        {parentsError && (
          <div role="alert" className="mt-3 flex items-center justify-between gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800">
            <span>{parentsError}</span>
            <button type="button" onClick={retryParents} className="font-bold underline">
              {text('إعادة المحاولة', 'Retry')}
            </button>
          </div>
        )}

        {feedback && (
          <p
            role={feedback.type === 'error' ? 'alert' : 'status'}
            className={`mt-3 rounded-lg px-3 py-2 text-xs font-semibold ${
              feedback.type === 'error'
                ? 'bg-rose-50 text-rose-800'
                : 'bg-emerald-50 text-emerald-800'
            }`}
          >
            {feedback.message}
          </p>
        )}
      </section>

      <section
        aria-label={text('قائمة المرفقات', 'Attachments list')}
        className="min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.025]"
      >
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-[minmax(200px,1fr)_190px_170px_auto] sm:items-end">
          <label className="min-w-0 text-xs font-bold text-slate-600">
            {text('البحث', 'Search')}
            <span className="relative mt-1 block">
              <Search
                size={15}
                aria-hidden="true"
                className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400"
              />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder={text('اسم الملف، الجهاز، البلاغ أو الرافع...', 'File name, device, ticket, or uploader...')}
                className={`${inputClass} ps-9`}
              />
            </span>
          </label>

          <label className="min-w-0 text-xs font-bold text-slate-600">
            {text('المصدر', 'Source')}
            <select
              value={filterParentType}
              onChange={(event) => setFilterParentType(event.target.value as AttachmentParentType | 'all')}
              className={`${inputClass} mt-1`}
            >
              <option value="all">{text('كل المصادر', 'All sources')}</option>
              <option value="device">{text('الأجهزة الطبية', 'Medical devices')}</option>
              {allowMaintenance && <option value="maintenance_record">{text('سجلات الصيانة', 'Maintenance records')}</option>}
              <option value="ticket">{text('البلاغات', 'Tickets')}</option>
            </select>
          </label>

          <label className="min-w-0 text-xs font-bold text-slate-600">
            {text('نوع الملف', 'File type')}
            <select
              value={filterMimeType}
              onChange={(event) => setFilterMimeType(event.target.value)}
              className={`${inputClass} mt-1`}
            >
              <option value="all">{text('كل الصيغ', 'All formats')}</option>
              <option value="application/pdf">PDF</option>
              <option value="image/jpeg">JPEG</option>
              <option value="image/png">PNG</option>
            </select>
          </label>

          {(search || filterParentType !== 'all' || filterMimeType !== 'all') && (
            <button
              type="button"
              onClick={() => {
                setSearch('')
                setFilterParentType('all')
                setFilterMimeType('all')
              }}
              className="h-10 rounded-lg border border-slate-200 px-3 text-xs font-bold text-slate-600 hover:bg-slate-50"
            >
              {text('مسح الفلاتر', 'Clear filters')}
            </button>
          )}
        </div>

        {loading ? (
          <div role="status" className="flex items-center justify-center gap-2 p-10 text-sm text-slate-500">
            <LoaderCircle size={18} className="animate-spin text-[#149978]" aria-hidden="true" />
            <span>{text('جارٍ تحميل المرفقات...', 'Loading attachments...')}</span>
          </div>
        ) : error ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 p-5 text-sm text-rose-800">
            <span>{error}</span>
            <button
              type="button"
              onClick={reload}
              className="inline-flex items-center gap-1 font-bold underline"
            >
              <RotateCw size={14} aria-hidden="true" />
              <span>{text('إعادة المحاولة', 'Retry')}</span>
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="px-5 py-14 text-center">
            <Paperclip size={28} className="mx-auto mb-2 text-slate-400" aria-hidden="true" />
            <p className="text-sm font-bold text-slate-700">{text('لا توجد مرفقات للعرض', 'No attachments to display')}</p>
            <p className="mt-1 text-xs text-slate-500">
              {text('يمكنك رفع مرفق جديد للأجهزة أو سجلات الصيانة أو البلاغات من الأعلى.', 'You can upload a new attachment for devices, maintenance records, or tickets above.')}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-start text-sm">
              <thead className="bg-slate-50 text-[11px] font-bold text-slate-500">
                <tr>
                  <th className="px-4 py-3">{text('الملف', 'File')}</th>
                  <th className="px-4 py-3">{text('المصدر', 'Source')}</th>
                  <th className="px-4 py-3">{text('العنصر المرتبط', 'Linked item')}</th>
                  <th className="px-4 py-3">{text('الحجم', 'Size')}</th>
                  <th className="px-4 py-3">{text('تاريخ الإضافة', 'Added date')}</th>
                  <th className="px-4 py-3">{text('الإجراءات', 'Actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((item) => (
                  <tr key={`${item.parent_type}:${item.id}`} className="transition-colors hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600">
                          {item.mime_type === 'application/pdf' ? (
                            <FileText size={15} aria-hidden="true" />
                          ) : (
                            <ImageIcon size={15} aria-hidden="true" />
                          )}
                        </span>
                        <div className="min-w-0">
                          <p className="break-all text-sm font-bold text-slate-800">{item.file_name}</p>
                          <p dir="ltr" className="text-start text-[11px] text-slate-500">
                            {item.mime_type}
                          </p>
                        </div>
                      </div>
                    </td>

                    <td className="px-4 py-3">
                      <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-bold text-slate-700">
                        {getParentTypeLabel(item.parent_type, language)}
                      </span>
                    </td>

                    <td className="px-4 py-3">
                      <Link
                        to={item.parent_path}
                        className="font-bold text-[#149978] hover:underline"
                      >
                        {displayParentLabel(item, language)}
                      </Link>
                      {item.parent_secondary_label && (
                        <p className="mt-0.5 text-xs text-slate-500">{displayDeviceName(item.parent_secondary_label, language)}</p>
                      )}
                    </td>

                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                      {formatLocalizedFileSize(item.file_size_bytes, language) ?? text('غير محدد', 'Not set')}
                    </td>

                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                      <p>{formatDate(item.created_at, locale, text('غير محدد', 'Not set'))}</p>
                      <p className="mt-0.5 text-[11px] text-slate-400">{displayDemoPersonName(item.uploaded_by.name, language)}</p>
                    </td>

                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => void openPreview(item)}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-bold text-[#173b50] hover:bg-slate-50"
                        >
                          <Eye size={13} aria-hidden="true" />
                          <span>{text('معاينة', 'Preview')}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDownload(item)}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50"
                        >
                          <Download size={13} aria-hidden="true" />
                          <span>{text('تحميل', 'Download')}</span>
                        </button>
                        {item.can_delete && (
                          <button
                            type="button"
                            disabled={deletingId === item.id}
                            onClick={() => void handleDelete(item)}
                            className="inline-flex h-8 items-center gap-1 rounded-lg border border-rose-200 px-2.5 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                          >
                            <Trash2 size={13} aria-hidden="true" />
                            <span>{text('حذف', 'Delete')}</span>
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <AttachmentPreviewModal
        attachment={previewTarget}
        blob={previewBlob}
        loading={previewLoading}
        error={previewError}
        onRetry={previewTarget ? () => void openPreview(previewTarget) : undefined}
        onClose={() => {
          setPreviewTarget(null)
          setPreviewBlob(null)
          setPreviewError(null)
        }}
      />
    </main>
  )
}
