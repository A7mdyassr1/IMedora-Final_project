import { ApiError } from '../services/apiClient'
import type { Language } from './translations'

/** Arabic texts of the backend's stable error codes. English uses the server's own message. */
const arabic: Record<string, string> = {
  network_error: 'تعذر الاتصال بالخادم. تحقق من الاتصال ثم حاول مرة أخرى.',
  forbidden: 'لا تملك صلاحية تنفيذ هذا الإجراء.',
  not_found: 'العنصر غير موجود أو غير متاح لك.',
  validation_error: 'بعض البيانات غير صحيحة. راجع الحقول وحاول مرة أخرى.',
  constraint_violation: 'إحدى القيم غير مقبولة. راجع البيانات.',
  conflict: 'يتعارض هذا التغيير مع بيانات موجودة.',
  file_too_large: 'حجم الملف أكبر من المسموح.',
  unsupported_file: 'نوع الملف غير مقبول أو الملف تالف.',
  attachment_limit_reached: 'وصلت إلى الحد الأقصى لعدد الملفات.',
}

export function addArabicErrors(more: Record<string, string>) { Object.assign(arabic, more) }

/** What to tell the user about a failed call, in their language. */
export function apiErrorText(reason: unknown, language: Language): string {
  if (!(reason instanceof ApiError)) return language === 'ar' ? 'حدث خطأ غير متوقع. حاول مرة أخرى.' : 'Something went wrong. Please try again.'
  if (language === 'en') return reason.message
  return arabic[reason.code] ?? (reason.status >= 500 ? 'حدث خطأ في الخادم. حاول مرة أخرى بعد قليل.' : 'تعذر تنفيذ الطلب. راجع البيانات وحاول مرة أخرى.')
}
