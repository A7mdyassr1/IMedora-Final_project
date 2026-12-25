import LoadingState from '../../../components/ui/loading-state'
import { useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, Package, Search } from 'lucide-react'
import { Link } from 'react-router-dom'

import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { useInventoryParts } from '../hooks/useInventoryData'
import { InventoryUnitLabel } from '../components/InventoryUnitDisplay'
import type { InventoryPart } from '../../../types/inventory.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayPartName } from '../../../locales/displayLabels'

function PartCard({ part }: { part: InventoryPart }) {
  const { language, text } = useLanguage()
  return <li className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
    <h3 className="break-words text-sm font-extrabold text-slate-800">{displayPartName(part.name, language)}</h3>
    <p dir="ltr" className="mt-1 text-start font-mono text-xs text-slate-500">{part.part_number}</p>
    <div className="mt-4 border-t border-slate-100 pt-3"><p className="text-xs text-slate-500">{text('وحدة القياس', 'Unit of measure')}</p><p className="mt-1 text-sm font-semibold text-slate-700"><InventoryUnitLabel unit={part.unit} /></p></div>
  </li>
}

export default function PartsListPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const { data, loading, error, retry } = useInventoryParts()
  const [search, setSearch] = useState('')
  const isAuthorized = Boolean(user && ['admin', 'biomedical_engineer', 'technician'].includes(user.role))
  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase()
    return data.filter((part) => {
      const displayName = displayPartName(part.name, language)
      return !term || `${part.name} ${displayName} ${part.part_number}`.toLocaleLowerCase().includes(term)
    })
  }, [data, language, search])
  const dir = getLanguageDirection(language)
  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft

  if (!isAuthorized) return <main dir={dir} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">{text('لا تملك صلاحية الاطلاع على قطع الغيار.', 'You do not have permission to view spare parts.')}</main>

  return <main dir={dir} className="mx-auto min-h-full w-full max-w-[1600px] space-y-6 pb-10 text-slate-800">
    <PageHeader
      section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')}
      current={text('قطع الغيار', 'Spare parts')}
      title={text('قائمة قطع الغيار', 'Spare parts list')}
      description={text('استعرض القطع المتوفرة ضمن مخزون مستشفاك.', 'Browse spare parts available in your hospital inventory.')}
      actions={<Link to="/inventory" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50] transition-colors hover:bg-slate-50"><BackIcon size={16} aria-hidden="true" />{text('العودة إلى المخزون', 'Back to inventory')}</Link>}
    />
    <nav aria-label={text('أقسام المخزون', 'Inventory sections')} className="flex flex-wrap gap-2 border-b border-slate-200 pb-3"><Link to="/inventory" className="rounded-lg px-3 py-2 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100">{text('حالة المخزون', 'Stock status')}</Link><Link to="/inventory/parts" aria-current="page" className="rounded-lg bg-[#e8f8f6] px-3 py-2 text-sm font-bold text-[#0e7560]">{text('قطع الغيار', 'Spare parts')}</Link></nav>
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.03]">
      <div className="border-b border-slate-100 p-4 sm:p-5"><h2 className="text-base font-extrabold text-[#173b50]">{text('القطع المسجلة في مستشفاك', 'Registered parts in your hospital')}</h2><p className="mt-1 text-sm leading-6 text-slate-500">{text('تعرض القائمة اسم القطعة ورقمها ووحدة القياس كما هي مسجلة في بيانات المخزون.', 'Lists part names, numbers, and units as recorded in inventory.')}</p>
        <label className="relative mt-4 block min-w-0"><span className="sr-only">{text('البحث عن قطعة غيار', 'Search for spare part')}</span><Search size={18} aria-hidden="true" className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={text('ابحث باسم القطعة أو رقمها', 'Search by part name or number')} className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white ps-9 pe-3 text-sm outline-none transition focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10" /></label>
      </div>
      {loading ? <LoadingState label={text('جارٍ تحميل قائمة قطع الغيار...', 'Loading spare parts list...')} />
        : error ? <div role="alert" className="flex flex-wrap items-center justify-between gap-3 p-5 text-sm text-rose-800"><span>{error}</span><button type="button" onClick={retry} className="font-bold underline">{text('إعادة المحاولة', 'Retry')}</button></div>
          : filtered.length === 0 ? <div className="p-8 text-center"><Package size={24} className="mx-auto mb-2 text-slate-400" aria-hidden="true" /><p className="text-sm font-bold text-slate-700">{data.length ? text('لا توجد قطع مطابقة للبحث.', 'No matching spare parts found.') : text('لا توجد قطع غيار مسجلة في مخزون مستشفاك.', 'No spare parts registered in your hospital inventory.')}</p>{search && <button type="button" onClick={() => setSearch('')} className="mt-3 text-sm font-bold text-[#0e7560] underline">{text('مسح البحث', 'Clear search')}</button>}</div>
            : <>
              <div className="hidden overflow-x-auto lg:block"><table className="w-full text-start"><thead className="bg-slate-50 text-xs font-bold text-slate-600"><tr><th className="px-5 py-3">{text('اسم القطعة', 'Part name')}</th><th className="px-5 py-3">{text('رقم القطعة', 'Part number')}</th><th className="px-5 py-3">{text('وحدة القياس', 'Unit')}</th></tr></thead><tbody className="divide-y divide-slate-100">{filtered.map((part) => <tr key={part.id} className="transition-colors hover:bg-slate-50/70"><td className="px-5 py-4 text-sm font-bold text-slate-800">{displayPartName(part.name, language)}</td><td dir="ltr" className="px-5 py-4 text-start font-mono text-xs text-slate-600">{part.part_number}</td><td className="px-5 py-4 text-sm text-slate-600"><InventoryUnitLabel unit={part.unit} /></td></tr>)}</tbody></table></div>
              <ul className="grid gap-3 p-3 lg:hidden">{filtered.map((part) => <PartCard key={part.id} part={part} />)}</ul>
            </>}
      {!loading && !error && filtered.length > 0 && <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">{text(`عدد القطع المعروضة: ${filtered.length}`, `Displayed parts: ${filtered.length}`)}</p>}
    </section>
  </main>
}
