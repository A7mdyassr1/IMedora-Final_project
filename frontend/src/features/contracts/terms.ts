import type { Language } from '../../locales/translations'
import type { ContractTerms, MaintenanceContract } from '../../types/contract.types'
import { fieldText } from './labels'

/** The terms a contract and an amendment share, as text while they are edited. */
export interface TermForm {
  value: string; payment_terms: string; preventive_visits_per_year: string; response_time_hours: string; repair_time_hours: string
  parts_included: boolean; exclusions: string; penalties: string; renewal_notice_days: string
}
export const termForm = (c?: MaintenanceContract | null): TermForm => ({
  value: c?.value ?? '', payment_terms: c?.payment_terms ?? '', preventive_visits_per_year: c?.preventive_visits_per_year?.toString() ?? '',
  response_time_hours: c?.response_time_hours?.toString() ?? '', repair_time_hours: c?.repair_time_hours?.toString() ?? '',
  parts_included: c?.parts_included ?? false, exclusions: c?.exclusions ?? '', penalties: c?.penalties ?? '', renewal_notice_days: c?.renewal_notice_days?.toString() ?? '30',
})
const whole = (value: string) => value.trim() === '' ? null : Number(value)
export const termInput = (form: TermForm): ContractTerms => ({
  value: form.value.trim() || null, payment_terms: form.payment_terms.trim() || null, preventive_visits_per_year: whole(form.preventive_visits_per_year),
  response_time_hours: whole(form.response_time_hours), repair_time_hours: whole(form.repair_time_hours), parts_included: form.parts_included,
  exclusions: form.exclusions.trim() || null, penalties: form.penalties.trim() || null, renewal_notice_days: whole(form.renewal_notice_days) ?? 30,
})
/** The first wrong term, or ''. Money: up to 12 digits and 2 decimals. */
export function termProblem(form: TermForm, language: Language): string {
  const text = (ar: string, en: string) => language === 'ar' ? ar : en
  if (form.value.trim() && !/^\d{1,12}(\.\d{1,2})?$/.test(form.value.trim())) return text('اكتب القيمة رقمًا موجبًا بحد أقصى خانتين عشريتين.', 'Enter the value as a positive number with at most 2 decimals.')
  const limits = [['preventive_visits_per_year', 0, 366], ['response_time_hours', 1, 8760], ['repair_time_hours', 1, 8760], ['renewal_notice_days', 0, 365]] as const
  for (const [key, low, high] of limits) {
    const value = form[key].trim()
    if (value && (!/^\d+$/.test(value) || Number(value) < low || Number(value) > high)) return `${fieldText(key, language)}: ${text(`رقم صحيح من ${low} إلى ${high}.`, `a whole number from ${low} to ${high}.`)}`
  }
  return ''
}
