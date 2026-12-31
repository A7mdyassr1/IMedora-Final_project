import { useEffect } from 'react'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'

interface ConfirmClearModalProps {
  open: boolean
  busy?: boolean
  onConfirm: () => void
  onCancel: () => void
}

export default function ConfirmClearModal({
  open,
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmClearModalProps) {
  const { language, text } = useLanguage()

  useEffect(() => {
    if (!open) return
    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape' && !busy) onCancel()
    }
    document.addEventListener('keydown', handleEscape)
    return () => document.removeEventListener('keydown', handleEscape)
  }, [open, busy, onCancel])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4"
      dir={getLanguageDirection(language)}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onCancel()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="clear-chat-title"
        className="w-full max-w-md rounded-2xl bg-white p-5 shadow-xl"
      >
        <h2 id="clear-chat-title" className="text-base font-extrabold text-[#173b50]">
          {text('تأكيد مسح المحادثة', 'Confirm clear conversation')}
        </h2>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          {text(
            'سيتم حذف جميع الرسائل داخل هذه المحادثة وإعادتها فارغة. لا يؤثر هذا الإجراء على بيانات الأجهزة أو الصيانة.',
            'All messages in this conversation will be deleted and it will be reset to empty. This action does not affect device or maintenance data.',
          )}
        </p>

        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-start">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="h-10 rounded-lg border border-slate-200 px-4 text-xs font-bold text-slate-600 hover:bg-slate-50 disabled:opacity-70"
          >
            {text('إلغاء', 'Cancel')}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className="h-10 rounded-lg bg-rose-700 px-4 text-xs font-bold text-white hover:bg-rose-800 disabled:opacity-70"
          >
            {text('تأكيد المسح', 'Confirm clear')}
          </button>
        </div>
      </section>
    </div>
  )
}
