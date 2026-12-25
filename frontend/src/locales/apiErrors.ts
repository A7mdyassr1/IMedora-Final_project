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
  maintenance_record_required: 'أضف سجل صيانة لهذا البلاغ قبل حله.',
  invalid_status_transition: 'لا يمكن تغيير حالة البلاغ بهذا الشكل. حدّث الصفحة وراجع حالته الحالية.',
  rate_limited: 'عدد المحاولات كبير. انتظر قليلًا ثم حاول مرة أخرى.',
  file_too_large: 'حجم الملف أكبر من المسموح.',
  unsupported_file: 'نوع الملف غير مقبول أو الملف تالف.',
  contract_locked: 'العقد الموقع لا يتغير إلا بملحق تعديل.',
  contract_incomplete: 'لا يمكن توقيع العقد قبل استكمال البيانات الناقصة.',
  report_too_large: 'عدد صفوف التقرير كبير جدًا. اختر فترة أقصر أو فلاتر أكثر.',
  in_use: 'هذا العنصر مرتبط ببيانات أخرى.',
  insufficient_stock: 'الكمية المطلوبة أكبر من المخزون المتاح.',
  opening_cost_required: 'الرصيد الحالي بدون سعر. أدخل تكلفته الافتتاحية أولًا.',
  part_not_stocked: 'هذه القطعة غير مسجلة في مخزون مستشفى الجهاز.',
  stock_changed: 'تغيّر رصيد بعض القطع بعد عدّها. أعد عدّها ثم حاول مرة أخرى.',
  attachment_limit_reached: 'وصلت إلى الحد الأقصى لعدد الملفات.',
}

/** Clearer Arabic texts where one code covers several situations: the server's fixed message -> Arabic. */
const messages: Record<string, string> = {
  'A user with this email already exists.': 'يوجد مستخدم بهذا البريد الإلكتروني.',
  'You cannot deactivate your own account.': 'لا يمكنك إيقاف حسابك.',
  'You cannot remove your own admin role.': 'لا يمكنك إزالة دور المسؤول عن حسابك.',
  'Hospital is inactive; users cannot be added to it.': 'المستشفى غير نشط، فلا يمكن إضافة مستخدمين إليه.',
  'Department does not belong to the selected hospital.': 'القسم المحدد لا يتبع المستشفى المختار.',
  'This hospital already has a contract with this number.': 'رقم العقد مستخدم من قبل في هذا المستشفى.',
  'A maintenance company with this Arabic name already exists.': 'توجد شركة صيانة بهذا الاسم العربي.',
  'The contract cannot end before it starts.': 'لا يمكن أن ينتهي العقد قبل تاريخ بدايته.',
  'The signing date cannot be in the future.': 'لا يمكن أن يكون تاريخ التوقيع في المستقبل.',
  'An amendment cannot be signed before the contract.': 'لا يمكن أن يسبق تاريخ توقيع الملحق تاريخ توقيع العقد.',
  'The amendment changes nothing.': 'لا يغيّر هذا الملحق أي شيء.',
  'A contract must cover at least one device.': 'يجب أن يغطي العقد جهازًا واحدًا على الأقل.',
  'The contract has already ended.': 'انتهى العقد بالفعل.',
  'A cancelled contract cannot be changed.': 'لا يمكن تغيير عقد ملغى.',
  'Archived devices cannot be added to a contract.': 'لا يمكن إضافة جهاز مؤرشف إلى عقد.',
  'A contract covers only devices of its own hospital.': 'لا يغطي العقد إلا أجهزة المستشفى نفسه.',
  'The maintenance company is archived.': 'شركة الصيانة مؤرشفة.',
  'The contract does not cover this device.': 'لا يغطي العقد هذا الجهاز.',
  'The visit date is outside the contract period.': 'تاريخ الزيارة خارج مدة العقد.',
  'A part with this part number already exists.': 'رقم القطعة مستخدم من قبل.',
  'This hospital already has a stock record for this part.': 'هذه القطعة مسجلة من قبل في مخزون هذا المستشفى.',
  'The target quantity cannot be below the minimum.': 'لا يمكن أن تقل الكمية المستهدفة عن الحد الأدنى.',
  'The receipt date cannot be in the future.': 'لا يمكن أن يكون تاريخ الاستلام في المستقبل.',
  'Supplier does not exist in your organization': 'المورد غير موجود أو مؤرشف.',
  'This part is archived': 'القطعة مؤرشفة، فلا يمكن استلام كميات جديدة منها.',
  'This stock already has a cost.': 'لهذا الرصيد تكلفة مسجلة من قبل، ولا تتغير إلا مع استلام كميات بسعر.',
  'One of the two hospitals has no price for this part.': 'القطعة بدون سعر في أحد المستشفيين. أدخل تكلفتها الافتتاحية أولًا.',
  'A part can have at most': 'وصلت القطعة إلى الحد الأقصى لعدد الصور.',
  'Only a draft count can be changed.': 'لا يمكن تعديل الجرد بعد اعتماده أو إلغائه.',
  'Hospital is inactive': 'المستشفى غير نشط، فلا يمكن تغيير مخزونه.',
  'The signed copy can be added after the contract is signed.': 'يمكن إضافة النسخة الموقعة بعد توقيع العقد.',
}

/** What to tell the user about a failed call, in their language. */
export function apiErrorText(reason: unknown, language: Language): string {
  if (!(reason instanceof ApiError)) return language === 'ar' ? 'حدث خطأ غير متوقع. حاول مرة أخرى.' : 'Something went wrong. Please try again.'
  if (language === 'en') return reason.message
  const known = Object.keys(messages).find((message) => reason.message.startsWith(message))
  if (known) return messages[known]
  return arabic[reason.code] ?? (reason.status >= 500 ? 'حدث خطأ في الخادم. حاول مرة أخرى بعد قليل.' : 'تعذر تنفيذ الطلب. راجع البيانات وحاول مرة أخرى.')
}
