import type { Language } from '../../locales/translations'
import { lookup, unknownText } from '../../utils/lookup'
import type { CompanyRef, ContractStatus, ContractType } from '../../types/contract.types'

type Pair = readonly [ar: string, en: string]
const say = (pair: Pair, language: Language) => pair[language === 'ar' ? 0 : 1]

export const statusLabels: Record<ContractStatus, Pair> = {
  draft: ['مسودة', 'Draft'], upcoming: ['لم يبدأ بعد', 'Upcoming'], active: ['ساري', 'Active'],
  expiring_soon: ['ينتهي قريبًا', 'Ending soon'], expired: ['منتهي', 'Ended'], cancelled: ['ملغى', 'Cancelled'],
}
const statusColors: Record<ContractStatus, string> = {
  draft: 'bg-slate-100 text-slate-700', upcoming: 'bg-sky-100 text-sky-800', active: 'bg-emerald-100 text-emerald-800',
  expiring_soon: 'bg-amber-100 text-amber-900', expired: 'bg-orange-100 text-orange-900', cancelled: 'bg-rose-100 text-rose-800',
}
export const typeLabels: Record<ContractType, Pair> = {
  full_service: ['خدمة شاملة', 'Full service'], preventive_only: ['صيانة وقائية فقط', 'Preventive only'],
  labour_only: ['أعمال فنية فقط', 'Labour only'], warranty: ['ضمان', 'Warranty'],
}
export const fieldLabels: Record<string, Pair> = {
  contract_number: ['رقم العقد', 'Contract number'], title: ['عنوان العقد', 'Title'], company_id: ['الشركة', 'Company'],
  contract_type: ['نوع العقد', 'Type'], start_date: ['تاريخ البداية', 'Start date'], end_date: ['تاريخ النهاية', 'End date'],
  value: ['القيمة', 'Value'], currency: ['العملة', 'Currency'], payment_terms: ['شروط السداد', 'Payment terms'],
  preventive_visits_per_year: ['الزيارات الوقائية سنويًا', 'Preventive visits per year'],
  response_time_hours: ['زمن الاستجابة (ساعة)', 'Response time (hours)'], repair_time_hours: ['زمن الإصلاح (ساعة)', 'Repair time (hours)'],
  parts_included: ['قطع الغيار مشمولة', 'Spare parts included'], exclusions: ['الاستثناءات', 'Exclusions'], penalties: ['الغرامات', 'Penalties'],
  renewal_notice_days: ['التنبيه قبل الانتهاء (يوم)', 'Notice before the end (days)'], notes: ['ملاحظات', 'Notes'],
  protocol_language: ['لغة البروتوكول', 'Protocol language'], protocol_clauses: ['بنود البروتوكول', 'Protocol clauses'],
}
const label = (labels: Record<string, Pair>, value: string, what: string, language: Language) => {
  const pair = lookup(labels, value, what)
  return pair ? say(pair, language) : unknownText(language)
}
export const statusColor = (status: ContractStatus) => lookup(statusColors, status, 'contract status') ?? 'bg-slate-100 text-slate-700'
export const statusText = (status: ContractStatus, language: Language) => label(statusLabels, status, 'contract status', language)
export const typeText = (type: ContractType, language: Language) => label(typeLabels, type, 'contract type', language)
export const fieldText = (field: string, language: Language) => fieldLabels[field] ? say(fieldLabels[field], language) : field
export const companyName = (company: Pick<CompanyRef, 'name_ar' | 'name_en'>, language: Language) => language === 'en' ? company.name_en || company.name_ar : company.name_ar
