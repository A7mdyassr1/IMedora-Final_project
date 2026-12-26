import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Building2, Plus, Search } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import LoadingState from '../../../components/ui/loading-state'
import DataTable, { type Column } from '../../../components/ui/DataTable'
import { Card, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { useDebounced } from '../../../hooks/useDebounced'
import { useLoad } from '../../../hooks/useLoad'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService } from '../../../services/contract.service'
import type { MaintenanceCompany } from '../../../types/contract.types'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import CompanyDialog from '../components/CompanyDialog'
import { CompanyLogo, NoAccess } from '../components/bits'
import { companyName } from '../labels'

const PAGE_SIZE = 12

export default function CompaniesPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [state, setState] = useState<'active' | 'archived' | 'all'>('active')
  const [page, setPage] = useState(1)
  const [adding, setAdding] = useState(false)
  const query = useDebounced(search)
  const allowed = Boolean(user && canReadMaintenance(user.role))
  const { data, loading, error, reload } = useLoad(allowed ? `${query}|${state}|${page}` : null, () => companyService.list({
    search: query, is_active: state === 'all' ? undefined : state === 'active', page, page_size: PAGE_SIZE,
  }))
  if (!allowed) return <NoAccess />

  const columns: Column<MaintenanceCompany>[] = [
    { key: 'name', heading: true, label: text('الشركة', 'Company'), render: (c) => <Link to={`/maintenance/companies/${c.id}`} className="inline-flex items-center gap-3 font-bold text-teal-800 hover:underline"><CompanyLogo company={c} />{companyName(c, language)}</Link> },
    { key: 'specialities', label: text('التخصصات', 'Specialities'), render: (c) => c.specialities ?? '—' },
    { key: 'contact', label: text('المسؤول', 'Contact'), render: (c) => c.contact_person ?? '—' },
    { key: 'phone', label: text('الهاتف', 'Phone'), render: (c) => c.phone ? <a href={`tel:${c.phone}`} dir="ltr" className="hover:underline">{c.phone}</a> : '—' },
    { key: 'state', label: text('الحالة', 'Status'), render: (c) => <span className={`rounded-full px-2.5 py-1 text-xs font-bold ${c.is_active ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-700'}`}>{c.is_active ? text('نشطة', 'Active') : text('مؤرشفة', 'Archived')}</span> },
  ]
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('إدارة الصيانة', 'Maintenance')} current={text('شركات الصيانة', 'Maintenance companies')} title={text('شركات الصيانة', 'Maintenance companies')}
        description={text('بيانات الشركات التي تتولى صيانة الأجهزة، وعقودها وزياراتها.', 'The companies that maintain your devices, with their contracts and visits.')}
        actions={user && canManage(user.role) && <button type="button" className={primaryButton} onClick={() => setAdding(true)}><Plus size={18} aria-hidden="true" />{text('إضافة شركة', 'Add company')}</button>} />
      <Card>
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-[minmax(0,1fr)_200px]">
          <label className="relative block"><Search size={16} aria-hidden="true" className="absolute start-3 top-3 text-slate-400" /><input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1) }} placeholder={text('ابحث بالاسم أو التخصص أو الهاتف', 'Search by name, speciality or phone')} aria-label={text('بحث في الشركات', 'Search companies')} className={`${filterClass} ps-9`} /></label>
          <select aria-label={text('الحالة', 'Status')} value={state} onChange={(event) => { setState(event.target.value as typeof state); setPage(1) }} className={filterClass}>
            <option value="active">{text('الشركات النشطة', 'Active companies')}</option><option value="archived">{text('المؤرشفة', 'Archived')}</option><option value="all">{text('الكل', 'All')}</option>
          </select>
        </div>
        {loading && !data ? <LoadingState label={text('جارٍ تحميل الشركات...', 'Loading companies...')} count={4} />
          : error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice></div>
          : !data?.total ? <EmptyState icon={<Building2 size={20} />} title={query || state !== 'active' ? text('لا توجد نتائج مطابقة', 'No matching companies') : text('لم تُضف أي شركة بعد', 'No company added yet')} />
          : <><DataTable label={text('شركات الصيانة', 'Maintenance companies')} columns={columns} rows={data.items} rowKey={(c) => c.id} /><div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} /></div></>}
      </Card>
      {adding && <CompanyDialog company={null} onClose={() => setAdding(false)} onSaved={(company) => navigate(`/maintenance/companies/${company.id}`)} />}
    </main>
  )
}
