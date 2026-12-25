import type { AssistantAnswerInfo } from './types/aiAssistant.types'

export type AnswerNotice = 'verified' | 'review' | 'documents' | 'documents_review' | 'general' | 'blocked'

/**
 * The ONE notice of an answer. The same rule as backend/app/services/ai_notice.py and the mobile app: only an answer from
 * hospital records that passed the claim-by-claim check is called verified; a missing status counts as not verified.
 */
export function noticeOf(info: Partial<AssistantAnswerInfo>): AnswerNotice {
  if (info.outcome === 'BLOCK') return 'blocked'
  const type = info.answer_type
    ?? (info.source === 'general_knowledge' ? 'general_knowledge' : info.source === 'rag_document' ? 'documents' : 'hospital_records')
  if (type === 'general_knowledge') return 'general'
  // NO_CHECKABLE_CLAIMS: it passed because there was nothing to check, so nothing was verified.
  const passed = info.outcome === 'PASS' && info.checked === true && info.reason_code !== 'NO_CHECKABLE_CLAIMS' && info.source !== 'mixed'
  if (type === 'documents') return passed ? 'documents' : 'documents_review'
  return passed ? 'verified' : 'review'
}

type Pair = readonly [ar: string, en: string]

export const NOTICE_TEXT: Record<AnswerNotice, Pair> = {
  verified: ['تم التحقق من سجلات IMedora', 'Verified against IMedora records'],
  review: ['لم يتم التحقق من هذا الرد، راجع السجل قبل الاعتماد عليه', 'This answer has not been verified. Check the record before relying on it'],
  documents: ['من الوثائق المرجعية', 'From the reference documents'],
  documents_review: ['لم يتم التحقق من هذا الرد، راجع الوثيقة قبل الاعتماد عليه', 'This answer has not been verified. Check the document before relying on it'],
  general: ['معلومات عامة، وليست من سجلات المستشفى', "General information, not from the hospital's records"],
  blocked: ['تم حجب هذه الإجابة: لم يتمكن التحقق التلقائي من تأكيد أنها آمنة للعرض. راجع السجلات في IMedora أو اطرح السؤال بصيغة أخرى.', 'This answer was withheld: the automatic verification could not confirm that it is safe to show. Check the records in IMedora or ask the question in a different way.'],
}

/** Plain words for the usual reason codes; the code itself is always shown beside them. */
export const REASON_TEXT: Record<string, Pair> = {
  REPLY_NOT_CHECKED_LANGUAGE: ['التحقق التلقائي من كل معلومة يعمل على الردود الإنجليزية فقط حاليا.', 'The claim-by-claim check currently supports English answers only.'],
  FIXED_SYSTEM_MESSAGE: ['رسالة ثابتة من النظام، لا توجد فيها معلومات للتحقق منها.', 'A fixed system message: there is nothing in it to check.'],
  NO_CHECKABLE_CLAIMS: ['لا يحتوي الرد على أرقام أو تواريخ أو رموز يمكن التحقق منها تلقائيا.', 'The answer holds no number, date or code that can be checked automatically.'],
  CLAIM_UNSUPPORTED: ['توجد معلومة في الرد لم يعثر على دليل عليها في السجلات.', 'Something in the answer has no evidence in the records.'],
  CLAIM_MISATTRIBUTED: ['توجد قيمة في الرد تخص سجلا آخر.', 'A value in the answer belongs to another record.'],
  RECORDS_CONFLICT: ['السجلات المستخدمة لا تتفق مع بعضها.', 'The records used disagree with each other.'],
  REPLY_INCOMPLETE: ['انقطع الرد قبل اكتماله.', 'The answer was cut off before it was complete.'],
  VERIFICATION_MISSING: ['لم تصل نتيجة التحقق من خدمة المساعد.', 'The assistant service sent no verification result.'],
}

export const RECORD_AREA_TEXT: Record<string, Pair> = {
  device: ['الأجهزة', 'Devices'], maintenance: ['الصيانة', 'Maintenance'], ticket: ['طلبات الصيانة', 'Maintenance tickets'],
  risk: ['إدارة المخاطر', 'Risk management'], qa: ['ضمان الجودة', 'Quality assurance'], inventory: ['المخزون', 'Inventory'],
  analytics: ['التحليلات', 'Analytics'],
}

/** Keeps 2026-12-20 in its order inside Arabic text, which would otherwise show it as 20-12-2026. */
export const isolateDates = (text: string) => text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, '\u2066$&\u2069')
