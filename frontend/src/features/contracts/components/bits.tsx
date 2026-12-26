import { Building2 } from 'lucide-react'

import PrivateImage from '../../../components/ui/PrivateImage'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import type { CompanyRef, ContractStatus } from '../../../types/contract.types'
import { formatNumber } from '../../../utils/format'
import { companyName, statusColor, statusText } from '../labels'

export function StatusBadge({ status }: { status: ContractStatus }) {
  const { language } = useLanguage()
  return <span className={`inline-flex whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ${statusColor(status)}`}>{statusText(status, language)}</span>
}

export function CompanyLogo({ company, size = 'h-10 w-14' }: { company: CompanyRef; size?: string }) {
  return (
    <span className={`grid shrink-0 place-items-center overflow-hidden rounded-lg border border-slate-200 bg-white p-1 text-slate-400 ${size}`}>
      <PrivateImage path={`/maintenance-companies/${company.id}/logo`} version={company.logo_version} alt="" className="max-h-full max-w-full object-contain" fallback={<Building2 size={18} aria-hidden="true" />} />
    </span>
  )
}

export function CompanyLabel({ company }: { company: CompanyRef }) {
  const { language } = useLanguage()
  return <span className="inline-flex min-w-0 items-center gap-2"><CompanyLogo company={company} size="h-8 w-11" /><span className="min-w-0 break-words">{companyName(company, language)}</span></span>
}

export function DaysRemaining({ days }: { days: number | null }) {
  const { language, text } = useLanguage()
  if (days === null) return <>—</>
  return <span className={days <= 30 ? 'font-bold text-amber-800' : ''}>{days === 0 ? text('ينتهي اليوم', 'Ends today') : text(`${formatNumber(days, language)} يوم`, `${days} days`)}</span>
}

/** Said plainly instead of an error. `managersOnly`: technicians read contracts, but this page only managers can open. */
export function NoAccess({ managersOnly = false }: { managersOnly?: boolean }) {
  const { language, text } = useLanguage()
  return <main dir={getLanguageDirection(language)} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">{managersOnly
    ? text('هذه الصفحة متاحة لمهندسي الأجهزة الطبية ومسؤولي النظام فقط.', 'This page is available to biomedical engineers and administrators only.')
    : text('عقود الصيانة وشركاتها متاحة للفنيين والمهندسين ومسؤولي النظام فقط.', 'Maintenance contracts and companies are available to technicians, engineers and administrators only.')}</main>
}
