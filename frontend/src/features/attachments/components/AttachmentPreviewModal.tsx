import { useEffect, useMemo } from 'react'
import { Download, ExternalLink, FileText, LoaderCircle, RotateCw, X } from 'lucide-react'

import type { AttachmentRecord } from '../../../types/attachment.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayDeviceName } from '../../../locales/displayLabels'

interface AttachmentPreviewModalProps {
  attachment: AttachmentRecord | null
  blob: Blob | null
  loading: boolean
  error: string | null
  onRetry?: () => void
  onClose: () => void
}

export default function AttachmentPreviewModal({
  attachment,
  blob,
  loading,
  error,
  onRetry,
  onClose,
}: AttachmentPreviewModalProps) {
  const { language, text } = useLanguage()
  const objectUrl = useMemo(() => (blob ? URL.createObjectURL(blob) : null), [blob])

  useEffect(() => {
    if (!objectUrl) return
    return () => {
      URL.revokeObjectURL(objectUrl)
    }
  }, [objectUrl])

  useEffect(() => {
    if (!attachment) return
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [attachment, onClose])

  if (!attachment) return null

  const isPdf = attachment.mime_type === 'application/pdf'
  const isImage = attachment.mime_type.startsWith('image/')

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/50 p-0 sm:items-center sm:p-5"
      dir={getLanguageDirection(language)}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="attachment-preview-title"
        className="flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-2xl bg-white shadow-xl sm:max-w-3xl sm:rounded-2xl"
      >
        <header className="flex items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div className="min-w-0">
            <p className="text-xs font-bold text-[#149978]">{text('معاينة المرفق', 'Attachment preview')}</p>
            <h2
              id="attachment-preview-title"
              className="mt-1 break-all text-base font-extrabold text-[#173b50]"
            >
              {attachment.file_name}
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              {displayDeviceName(attachment.parent_label, language)} · <span dir="ltr">{attachment.mime_type}</span>
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label={text('إغلاق المعاينة', 'Close preview')}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <div className="min-h-64 flex-1 overflow-auto bg-slate-50 p-4 sm:p-6">
          {loading ? (
            <div role="status" className="flex min-h-56 items-center justify-center gap-2 text-sm text-slate-500">
              <LoaderCircle size={18} className="animate-spin text-[#149978]" aria-hidden="true" />
              <span>{text('جارٍ تحميل محتوى المرفق...', 'Loading attachment content...')}</span>
            </div>
          ) : error ? (
            <div role="alert" className="flex min-h-56 flex-col items-center justify-center gap-3 text-center">
              <p className="text-sm font-semibold text-rose-700">{error}</p>
              {onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#149978] px-3 text-xs font-bold text-white"
                >
                  <RotateCw size={14} aria-hidden="true" />
                  <span>{text('إعادة المحاولة', 'Retry')}</span>
                </button>
              )}
            </div>
          ) : objectUrl && isImage ? (
            <div className="flex items-center justify-center">
              <img
                src={objectUrl}
                alt={attachment.file_name}
                className="max-h-[65dvh] max-w-full rounded-xl border border-slate-200 bg-white object-contain shadow-sm"
              />
            </div>
          ) : objectUrl && isPdf ? (
            <iframe
              src={objectUrl}
              title={attachment.file_name}
              className="h-[62dvh] w-full rounded-xl border border-slate-200 bg-white"
            />
          ) : (
            <div className="flex min-h-56 flex-col items-center justify-center gap-2 text-center text-slate-500">
              <FileText size={30} aria-hidden="true" />
              <p className="text-sm">{text('تعذر عرض معاينة مباشرة لهذا الملف، يمكنك تحميله.', 'Cannot preview this file directly; you can download it instead.')}</p>
            </div>
          )}
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-white px-5 py-3">
          <div className="flex flex-wrap items-center gap-2">
            {objectUrl && (
              <>
                <a
                  href={objectUrl}
                  download={attachment.file_name}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#149978] px-3 text-xs font-bold text-white transition hover:bg-[#0e7560]"
                >
                  <Download size={14} aria-hidden="true" />
                  <span>{text('تحميل الملف', 'Download file')}</span>
                </a>
                <a
                  href={objectUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-3 text-xs font-bold text-[#173b50] transition hover:bg-slate-50"
                >
                  <ExternalLink size={14} aria-hidden="true" />
                  <span>{text('فتح في نافذة جديدة', 'Open in new tab')}</span>
                </a>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={onClose}
            className="h-9 rounded-lg border border-slate-200 px-4 text-xs font-bold text-slate-600 hover:bg-slate-50"
          >
            {text('إغلاق', 'Close')}
          </button>
        </footer>
      </section>
    </div>
  )
}
