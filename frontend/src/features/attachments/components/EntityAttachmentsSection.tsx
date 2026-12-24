import { useState } from 'react'
import { Download, Eye, FileText, Image as ImageIcon, LoaderCircle, Paperclip, Trash2, Upload } from 'lucide-react'

import { attachmentService } from '../../../services/attachment.service'
import {
  ENTITY_ATTACHMENT_MAX_COUNT,
  type AttachmentRecord,
} from '../../../types/attachment.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import type { Language } from '../../../locales/translations'
import { displayDemoPersonName, formatLocalizedFileSize } from '../../../locales/displayLabels'
import { useAttachments } from '../hooks/useAttachments'
import AttachmentPreviewModal from './AttachmentPreviewModal'

interface EntityAttachmentsSectionProps {
  parentType: 'device' | 'maintenance_record'
  parentId: string
  canUpload: boolean
  title?: string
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

function translateAttachmentError(error: unknown, fallback: string, language: Language): string {
  const isEn = language === 'en'
  const message = error instanceof Error ? error.message : ''
  if (message.includes('at most 20')) return isEn ? 'Maximum limit of 20 attachments reached for this item.' : 'تم الوصول للحد الأقصى (٢٠ مرفقًا) لهذا العنصر.'
  if (message.includes('PDF, JPEG, and PNG')) return isEn ? 'Only PDF files or JPEG/PNG images are allowed.' : 'يسمح فقط برفع ملفات PDF أو صور JPEG أو PNG.'
  if (message.includes('invalid')) return isEn ? 'The selected file is corrupted or does not match the required format.' : 'الملف المختار تالف أو لا يطابق الصيغة المطلوبة.'
  if (message.includes('non-empty')) return isEn ? 'The selected file is empty.' : 'الملف المختار فارغ.'
  if (message.includes('not allowed')) return isEn ? 'You do not have permission to perform this action on attachments.' : 'لا تملك صلاحية تنفيذ هذا الإجراء على المرفقات.'
  return fallback
}

export default function EntityAttachmentsSection({
  parentType,
  parentId,
  canUpload,
  title,
}: EntityAttachmentsSectionProps) {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const sectionTitle = title ?? text('المرفقات والملفات', 'Attachments & files')
  const { caller, items, loading, error, reload } = useAttachments({
    parent_type: parentType,
    parent_id: parentId,
    page_size: 50,
  })
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)
  const [previewTarget, setPreviewTarget] = useState<AttachmentRecord | null>(null)
  const [previewBlob, setPreviewBlob] = useState<Blob | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)

  async function handleFileSelect(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? [])
    event.currentTarget.value = ''
    if (!caller || !files.length || busy) return

    if (items.length + files.length > ENTITY_ATTACHMENT_MAX_COUNT) {
      setFeedback({
        type: 'error',
        message: text(
          `يمكن إرفاق ${ENTITY_ATTACHMENT_MAX_COUNT} ملفات كحد أقصى لهذا العنصر.`,
          `You can attach up to ${ENTITY_ATTACHMENT_MAX_COUNT} files for this item.`,
        ),
      })
      return
    }

    setBusy(true)
    setFeedback(null)
    try {
      for (const file of files) {
        await attachmentService.uploadAttachment(
          { parent_type: parentType, parent_id: parentId, file },
          caller,
        )
      }
      setFeedback({ type: 'success', message: text('تم رفع المرفقات بنجاح.', 'Attachments uploaded successfully.') })
      reload()
    } catch (reason) {
      setFeedback({
        type: 'error',
        message: translateAttachmentError(
          reason,
          text('تعذر رفع المرفق. يرجى التحقق من نوع الملف والمحاولة مجددًا.', 'Could not upload attachment. Check the file type and try again.'),
          language,
        ),
      })
    } finally {
      setBusy(false)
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
      setPreviewError(text('تعذر تحميل ملف المرفق للمعاينة.', 'Could not load attachment file for preview.'))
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
    if (!caller || busy || !item.can_delete) return
    setBusy(true)
    setFeedback(null)
    try {
      await attachmentService.deleteAttachment(item.id, caller)
      setFeedback({ type: 'success', message: text('تم حذف المرفق.', 'Attachment deleted.') })
      reload()
    } catch (reason) {
      setFeedback({
        type: 'error',
        message: translateAttachmentError(reason, text('تعذر حذف المرفق.', 'Could not delete attachment.'), language),
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section
        dir={getLanguageDirection(language)}
        className="overflow-hidden rounded-2xl border border-slate-200 bg-white"
        aria-label={sectionTitle}
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
          <div className="flex items-center gap-2">
            <span className="grid h-9 w-9 place-items-center rounded-lg bg-teal-50 text-teal-700">
              <Paperclip size={18} aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-bold text-slate-900">{sectionTitle}</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                {text('ملفات PDF أو صور JPEG / PNG', 'PDF files or JPEG / PNG images')} · {items.length} / {ENTITY_ATTACHMENT_MAX_COUNT}
              </p>
            </div>
          </div>

          {canUpload && (
            <label className="inline-flex min-h-9 cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-[#149978] px-3 text-xs font-bold text-white transition hover:bg-[#0e7560] has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60">
              {busy ? (
                <LoaderCircle size={14} className="animate-spin" aria-hidden="true" />
              ) : (
                <Upload size={14} aria-hidden="true" />
              )}
              <span>{busy ? text('جارٍ الرفع...', 'Uploading...') : text('رفع مرفق', 'Upload attachment')}</span>
              <input
                type="file"
                accept="application/pdf,image/jpeg,image/png"
                multiple
                onChange={(event) => void handleFileSelect(event)}
                disabled={busy || items.length >= ENTITY_ATTACHMENT_MAX_COUNT}
                className="sr-only"
              />
            </label>
          )}
        </div>

        <div className="p-4 sm:p-5">
          {feedback && (
            <p
              role={feedback.type === 'error' ? 'alert' : 'status'}
              className={`mb-3 rounded-lg px-3 py-2 text-xs font-semibold ${
                feedback.type === 'error'
                  ? 'bg-rose-50 text-rose-800'
                  : 'bg-emerald-50 text-emerald-800'
              }`}
            >
              {feedback.message}
            </p>
          )}

          {loading ? (
            <div role="status" className="flex items-center justify-center gap-2 py-6 text-sm text-slate-500">
              <LoaderCircle size={16} className="animate-spin text-teal-700" aria-hidden="true" />
              <span>{text('جارٍ تحميل المرفقات...', 'Loading attachments...')}</span>
            </div>
          ) : error ? (
            <div role="alert" className="flex items-center justify-between gap-2 rounded-lg bg-rose-50 p-3 text-xs text-rose-800">
              <span>{error}</span>
              <button type="button" onClick={reload} className="font-bold underline">
                {text('إعادة المحاولة', 'Retry')}
              </button>
            </div>
          ) : items.length === 0 ? (
            <p className="rounded-lg bg-slate-50 px-3 py-4 text-center text-sm text-slate-500">
              {text('لا توجد مرفقات ملفات مرفوعة حتى الآن.', 'No uploaded file attachments yet.')}
            </p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {items.map((item) => {
                const fileSize = formatLocalizedFileSize(item.file_size_bytes, language)
                return (
                  <li
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                  >
                    <div className="flex min-w-0 items-start gap-2.5">
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600">
                        {item.mime_type === 'application/pdf' ? (
                          <FileText size={16} aria-hidden="true" />
                        ) : (
                          <ImageIcon size={16} aria-hidden="true" />
                        )}
                      </span>
                      <div className="min-w-0">
                        <p className="break-all text-sm font-bold text-slate-800">{item.file_name}</p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {formatDate(item.created_at, locale, text('غير محدد', 'Not set'))}
                          {fileSize ? ` · ${fileSize}` : ''}
                          {` · ${displayDemoPersonName(item.uploaded_by.name, language)}`}
                        </p>
                      </div>
                    </div>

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
                          disabled={busy}
                          onClick={() => void handleDelete(item)}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-rose-200 px-2.5 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                        >
                          <Trash2 size={13} aria-hidden="true" />
                          <span>{text('حذف', 'Delete')}</span>
                        </button>
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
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
    </>
  )
}
