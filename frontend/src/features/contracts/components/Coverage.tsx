import { useState } from 'react'
import { Link } from 'react-router-dom'
import { FileCheck2, FileX2 } from 'lucide-react'

import { Field, Notice } from '../../../components/ui/form'
import { inputClass } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService, contractService } from '../../../services/contract.service'
import { formatDay } from '../../../utils/format'
import { companyName, typeText } from '../labels'
import { CompanyLogo, DaysRemaining, StatusBadge } from './bits'

/** The contract that covers a device today, with the company to call. Staff only: the caller checks the role. */
export function CoverageCard({ deviceId, title }: { deviceId: string; title: string }) {
  const { language, text } = useLanguage()
  const { data, error } = useLoad(deviceId, () => contractService.forDevice(deviceId), ['contracts'])
  if (error) return <Notice tone="error">{apiErrorText(error, language)}</Notice>
  if (!data) return <div className="skeleton h-28 w-full rounded-xl" role="status" aria-label={text('جارٍ تحميل التغطية...', 'Loading coverage...')} />
  if (!data.length) return <section className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600 shadow-sm"><FileX2 size={20} className="shrink-0 text-slate-400" aria-hidden="true" /><p><strong className="block text-[#173b50]">{title}</strong>{text('لا يغطي هذا الجهاز أي عقد صيانة ساري.', 'No maintenance contract in force covers this device.')}</p></section>
  return (
    <section className="rounded-xl border border-teal-200 bg-white p-4 shadow-sm" aria-label={title}>
      <h2 className="mb-3 flex items-center gap-2 text-base font-extrabold text-[#173b50]"><FileCheck2 size={18} className="text-teal-700" aria-hidden="true" />{title}</h2>
      <ul className="space-y-4">
        {data.map((item) => <li key={item.contract_id} className="flex flex-wrap items-start gap-4">
          <CompanyLogo company={item.company} size="h-14 w-20" />
          <div className="min-w-0 flex-1 text-sm">
            <p className="flex flex-wrap items-center gap-2"><Link to={`/maintenance/contracts/${item.contract_id}`} className="font-bold text-teal-800 hover:underline"><span dir="auto">{item.title}</span> <span dir="ltr" className="text-xs font-normal">({item.contract_number})</span></Link><StatusBadge status={item.status} /></p>
            <p className="mt-1 text-slate-700">{companyName(item.company, language)}{item.company.contact_person && ` · ${item.company.contact_person}`}{item.company.phone && <> · <a href={`tel:${item.company.phone}`} dir="ltr" className="font-bold text-teal-800 hover:underline">{item.company.phone}</a></>}{item.company.email && <> · <a href={`mailto:${item.company.email}`} dir="ltr" className="text-teal-800 hover:underline">{item.company.email}</a></>}</p>
            <p className="mt-1 text-xs leading-6 text-slate-500">{typeText(item.contract_type, language)} · {text('حتى', 'until')} {formatDay(item.end_date, language)} (<DaysRemaining days={item.days_remaining} />){item.response_time_hours && ` · ${text(`الاستجابة خلال ${item.response_time_hours} ساعة`, `response within ${item.response_time_hours} h`)}`} · {item.parts_included ? text('قطع الغيار مشمولة', 'spare parts included') : text('قطع الغيار غير مشمولة', 'spare parts not included')}</p>
          </div>
        </li>)}
      </ul>
    </section>
  )
}

export interface CompanyVisit { contract_id?: string; company_id?: string; external_technician?: string }

/** Who did the work: the hospital's team, a contract's company, or a company without a contract. */
export function CompanyVisitFields({ deviceId, value, onChange, disabled }: { deviceId: string; value: CompanyVisit; onChange: (value: CompanyVisit) => void; disabled?: boolean }) {
  const { language, text } = useLanguage()
  const [open, setOpen] = useState(false)
  const contracts = useLoad(open && deviceId ? deviceId : null, () => contractService.list({ device_id: deviceId, status: ['active', 'expiring_soon', 'expired'], page_size: 50, sort: 'end_date', order: 'desc' }))
  const companies = useLoad(open ? 'companies' : null, companyService.all)
  const choice = value.contract_id ? `contract:${value.contract_id}` : value.company_id ? `company:${value.company_id}` : ''
  const error = contracts.error ?? companies.error
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3">
      <label className="flex min-h-10 cursor-pointer items-center gap-3 text-sm font-semibold text-slate-700"><input type="checkbox" checked={open} disabled={disabled || !deviceId} onChange={() => { setOpen(!open); onChange({}) }} className="h-4 w-4 accent-teal-700" />{text('نفّذت العمل شركة صيانة', 'A maintenance company did the work')}</label>
      {open && <div className="mt-2 grid gap-3 sm:grid-cols-2">
        <Field label={text('العقد أو الشركة', 'Contract or company')} required>
          <select required value={choice} disabled={disabled} onChange={(event) => { const [kind, id] = event.target.value.split(':'); onChange({ external_technician: value.external_technician, ...(kind === 'contract' ? { contract_id: id } : kind === 'company' ? { company_id: id } : {}) }) }} className={inputClass}>
            <option value="">{contracts.loading || companies.loading ? text('جارٍ التحميل...', 'Loading...') : text('اختر', 'Choose')}</option>
            {Boolean(contracts.data?.total) && <optgroup label={text('عقود تغطي هذا الجهاز', 'Contracts covering this device')}>{contracts.data?.items.map((c) => <option key={c.id} value={`contract:${c.id}`}>{c.contract_number} · {companyName(c.company, language)}</option>)}</optgroup>}
            <optgroup label={text('بدون عقد', 'Without a contract')}>{companies.data?.map((c) => <option key={c.id} value={`company:${c.id}`}>{companyName(c, language)}</option>)}</optgroup>
          </select>
        </Field>
        <Field label={text('اسم فني الشركة', 'Company technician')}><input maxLength={255} dir="auto" value={value.external_technician ?? ''} disabled={disabled} onChange={(event) => onChange({ ...value, external_technician: event.target.value })} className={inputClass} /></Field>
        {error !== null && <div className="sm:col-span-2"><Notice tone="error">{apiErrorText(error, language)}</Notice></div>}
      </div>}
    </fieldset>
  )
}
