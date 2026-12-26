import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CalendarClock, CircleCheck, FilePen, FileText, FileX, Plus, Search, Wallet } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import ReportButton from '../../../components/ui/ReportButton'
import LoadingState from '../../../components/ui/loading-state'
import SummaryCard from '../../../components/ui/SummaryCard'
import { Card, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { useDebounced } from '../../../hooks/useDebounced'
import { useLoad } from '../../../hooks/useLoad'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { displayHospitalName } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService, contractService } from '../../../services/contract.service'
import { referenceService } from '../../../services/reference.service'
import type { ContractStatus, ContractType } from '../../../types/contract.types'
import { formatMoney, formatNumber } from '../../../utils/format'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import ContractTable from '../components/ContractTable'
import { NoAccess } from '../components/bits'
import { companyName, statusLabels, statusText, typeLabels, typeText } from '../labels'

const PAGE_SIZE = 10

export default function ContractsPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('search') ?? '')
  const query = useDebounced(search)
  const allowed = Boolean(user && canReadMaintenance(user.role))
  const pick = (key: string) => params.get(key) ?? ''
  const status = pick('status'), type = pick('type'), company = pick('company'), hospital = pick('hospital'), page = Number(pick('page')) || 1
  // "In force" is active + ending soon.
  const statuses = status === 'in_force' ? ['active', 'expiring_soon'] : status ? [status] : undefined
  const common = { search: query, contract_type: type, company_id: company, hospital_id: hospital }
  const key = JSON.stringify(common)
  const list = useLoad(allowed ? `${key}|${status}|${page}` : null, () => contractService.list({ ...common, status: statuses, page, page_size: PAGE_SIZE }), ['contracts'])
  const summary = useLoad(allowed ? key : null, () => contractService.summary(common), ['contracts'])
  const companies = useLoad(allowed ? 'companies' : null, companyService.all)
  const hospitals = useLoad(allowed && user?.role === 'admin' ? 'hospitals' : null, referenceService.hospitals)
  if (!allowed) return <NoAccess />

  function set(key: string, value: string) {
    setParams((old) => { const next = new URLSearchParams(old); if (value) next.set(key, value); else next.delete(key); if (key !== 'page') next.delete('page'); return next }, { replace: true })
  }
  const s = summary.data
  const number = (value: number | null | undefined) => value === undefined || value === null ? '—' : formatNumber(value, language)
  const card = (id: string, label: string, value: number | null | undefined, icon: typeof FileText, tone: 'teal' | 'amber' | 'slate' | 'rose') =>
    <SummaryCard label={label} value={number(value)} icon={icon} tone={tone} active={status === id} onClick={() => set('status', status === id ? '' : id)} />
  const filtered = Boolean(query || status || type || company || hospital)

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('إدارة الصيانة', 'Maintenance')} current={text('عقود الصيانة', 'Maintenance contracts')} title={text('عقود الصيانة', 'Maintenance contracts')}
        description={text('تابع العقود والأجهزة المشمولة ومواعيد الانتهاء والزيارات المتفق عليها.', 'Follow contracts, covered devices, end dates and agreed visits.')}
        actions={<div className="flex flex-wrap gap-2"><ReportButton type="contracts" title={text('قائمة عقود الصيانة', 'Maintenance contracts')} excel filters={{ search: query, contract_type: type, company_id: company, hospital_id: hospital, contract_status: statuses }} />{user && canManage(user.role) && <><Link to="/maintenance/contracts/template" className={secondaryButton}><FilePen size={16} aria-hidden="true" />{text('قالب البروتوكول', 'Protocol template')}</Link><Link to="/maintenance/contracts/new" className={primaryButton}><Plus size={18} aria-hidden="true" />{text('عقد جديد', 'New contract')}</Link></>}</div>} />
      <section aria-label={text('ملخص العقود', 'Contract summary')} className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        {card('in_force', text('عقود سارية', 'In force'), s && s.by_status.active + s.by_status.expiring_soon, CircleCheck, 'teal')}
        {card('expiring_soon', text('تنتهي قريبًا', 'Ending soon'), s?.by_status.expiring_soon, CalendarClock, 'amber')}
        {card('draft', text('مسودات', 'Drafts'), s?.by_status.draft, FilePen, 'slate')}
        {card('expired', text('منتهية', 'Ended'), s?.by_status.expired, FileX, 'rose')}
        {s?.value_in_force !== null && <SummaryCard className="col-span-2 lg:col-span-1" label={text('قيمة العقود السارية', 'Value in force')} icon={Wallet} tone="teal"
          value={!s ? '—' : Object.entries(s.value_in_force ?? {}).map(([currency, value]) => formatMoney(value, currency, language)).join(' + ') || formatMoney('0', 'EGP', language)} small />}
      </section>
      <Card>
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))]">
          <label className="relative block sm:col-span-2 xl:col-span-1"><Search size={16} aria-hidden="true" className="absolute start-3 top-3 text-slate-400" /><input type="search" value={search} onChange={(event) => { setSearch(event.target.value); if (page > 1) set('page', '') }} placeholder={text('ابحث برقم العقد أو العنوان أو الشركة', 'Search by number, title or company')} aria-label={text('بحث في العقود', 'Search contracts')} className={`${filterClass} ps-9`} /></label>
          <select aria-label={text('الحالة', 'Status')} value={status} onChange={(event) => set('status', event.target.value)} className={filterClass}><option value="">{text('كل الحالات', 'All statuses')}</option><option value="in_force">{text('سارية (الكل)', 'In force (all)')}</option>{(Object.keys(statusLabels) as ContractStatus[]).map((id) => <option key={id} value={id}>{statusText(id, language)}</option>)}</select>
          <select aria-label={text('نوع العقد', 'Contract type')} value={type} onChange={(event) => set('type', event.target.value)} className={filterClass}><option value="">{text('كل الأنواع', 'All types')}</option>{(Object.keys(typeLabels) as ContractType[]).map((id) => <option key={id} value={id}>{typeText(id, language)}</option>)}</select>
          <select aria-label={text('الشركة', 'Company')} value={company} onChange={(event) => set('company', event.target.value)} className={filterClass}><option value="">{text('كل الشركات', 'All companies')}</option>{companies.data?.map((c) => <option key={c.id} value={c.id}>{companyName(c, language)}</option>)}</select>
          {user?.role === 'admin' && <select aria-label={text('المستشفى', 'Hospital')} value={hospital} onChange={(event) => set('hospital', event.target.value)} className={filterClass}><option value="">{text('كل المستشفيات', 'All hospitals')}</option>{hospitals.data?.map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select>}
        </div>
        {list.loading && !list.data ? <LoadingState label={text('جارٍ تحميل العقود...', 'Loading contracts...')} count={5} />
          : list.error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={list.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(list.error, language)}</Notice></div>
          : !list.data?.total ? <EmptyState icon={<FileText size={20} />} title={filtered ? text('لا توجد عقود مطابقة', 'No matching contracts') : text('لا توجد عقود بعد', 'No contracts yet')} action={filtered && <button type="button" className={secondaryButton} onClick={() => { setSearch(''); setParams({}, { replace: true }) }}>{text('مسح الفلاتر', 'Clear filters')}</button>} />
          : <><ContractTable contracts={list.data.items} /><div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={list.data.total} onChange={(next) => set('page', String(next))} /></div></>}
      </Card>
    </main>
  )
}
