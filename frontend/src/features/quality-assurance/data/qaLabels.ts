import type { QARecordType, QAStatus } from '../../../types/qualityAssurance.types'
import type { Language } from '../../../locales/translations'
import { displayQAStatus, displayQAType } from '../../../locales/displayLabels'

export const qaTypeLabels: Record<QARecordType, string> = {
  inspection: 'فحص',
  calibration: 'معايرة',
  compliance: 'امتثال',
}

export function getQATypeLabel(type: QARecordType, language: Language = 'ar'): string {
  return displayQAType(type, language)
}

export const qaTypes: QARecordType[] = ['inspection', 'calibration', 'compliance']

export const qaStatusLabels: Record<QAStatus, string> = {
  pending: 'قيد الانتظار',
  pass: 'ناجح',
  fail: 'غير ناجح',
}

export function getQAStatusLabel(status: QAStatus, language: Language = 'ar'): string {
  return displayQAStatus(status, language)
}

export const qaStatusStyles: Record<QAStatus, string> = {
  pending: 'border-amber-200 bg-amber-50 text-amber-900',
  pass: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  fail: 'border-rose-200 bg-rose-50 text-rose-800',
}
