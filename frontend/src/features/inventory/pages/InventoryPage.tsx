import LoadingState from '../../../components/ui/loading-state'
import { useMemo, useState } from 'react'
import { CircleCheck, CircleX, Package, Search, TriangleAlert } from 'lucide-react'
import { Link } from 'react-router-dom'

import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { useInventoryItems } from '../hooks/useInventoryData'
import { InventoryQuantity } from '../components/InventoryUnitDisplay'
import type { InventoryItem, InventoryStockStatus } from '../../../types/inventory.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayInventoryStatus, displayPartName } from '../../../locales/displayLabels'

const statusStyles: Record<InventoryStockStatus, string> = {
  available: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  low_stock: 'bg-amber-50 text-amber-900 ring-amber-200',
  out_of_stock: 'bg-rose-50 text-rose-800 ring-rose-200',
}

const statusIcons: Record<InventoryStockStatus, typeof CircleCheck> = {
  available: CircleCheck,
  low_stock: TriangleAlert,
  out_of_stock: CircleX,
}

function StockStatus({ status }: { status: InventoryStockStatus }) {
  const { language } = useLanguage()
  const Icon = statusIcons[status]
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ring-1 ring-inset ${statusStyles[status]}`}>
    <Icon size={14} aria-hidden="true" />{displayInventoryStatus(status, language)}
  </span>
}

function InventoryRow({ item }: { item: InventoryItem }) {
  const { language, text } = useLanguage()
  return <tr className="border-t border-slate-100 transition-colors hover:bg-slate-50/70">
    <td className="px-5 py-4"><p className="font-bold text-slate-800">{displayPartName(item.part.name, language)}</p><p dir="ltr" className="mt-1 text-start font-mono text-xs text-slate-500">{item.part.part_number}</p></td>
    <td className="px-5 py-4 text-sm font-bold tabular-nums text-slate-800"><InventoryQuantity quantity={item.quantity_on_hand} unit={item.part.unit} /></td>
    <td className="px-5 py-4 text-sm tabular-nums text-slate-600">{item.reorder_threshold === null ? text('غير محدد', 'Not specified') : <InventoryQuantity quantity={item.reorder_threshold} unit={item.part.unit} />}</td>
    <td className="px-5 py-4"><StockStatus status={item.status} /></td>
  </tr>
}

function InventoryCard({ item }: { item: InventoryItem }) {
  const { language, text } = useLanguage()
  return <li className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
    <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><h3 className="break-words text-sm font-extrabold text-slate-800">{displayPartName(item.part.name, language)}</h3><p dir="ltr" className="mt-1 text-start font-mono text-xs text-slate-500">{item.part.part_number}</p></div><StockStatus status={item.status} /></div>
    <dl className="mt-4 grid grid-cols-2 gap-3 text-xs"><div><dt className="text-slate-500">{text('الكمية المتاحة', 'Available quantity')}</dt><dd className="mt-1 font-bold text-slate-800"><InventoryQuantity quantity={item.quantity_on_hand} unit={item.part.unit} /></dd></div><div><dt className="text-slate-500">{text('الحد الأدنى للمخزون', 'Minimum stock')}</dt><dd className="mt-1 text-slate-700">{item.reorder_threshold === null ? text('غير محدد', 'Not specified') : <InventoryQuantity quantity={item.reorder_threshold} unit={item.part.unit} />}</dd></div></dl>
  </li>
}

interface SummaryCardProps {
  title: string
  count: number | string
  tone: string
  icon: typeof Package
}

function SummaryCard({ title, count, tone, icon: Icon }: SummaryCardProps) {
  return <article className={`flex min-w-0 items-center gap-3 rounded-xl border bg-white p-4 ${tone}`}>
    <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-current/5"><Icon size={20} aria-hidden="true" /></span>
    <div className="min-w-0"><p className="text-xs font-semibold text-slate-500">{title}</p><p className="mt-1 text-2xl font-extrabold tabular-nums text-slate-900">{count}</p></div>
  </article>
}

export default function InventoryPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const { data, loading, error, retry } = useInventoryItems()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<InventoryStockStatus | ''>('')
  const isAuthorized = Boolean(user && ['admin', 'biomedical_engineer', 'technician'].includes(user.role))
  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase()
    return data.filter((item) => {
      const displayName = displayPartName(item.part.name, language)
      const matchesSearch = !term || `${item.part.name} ${displayName} ${item.part.part_number}`.toLocaleLowerCase().includes(term)
      return matchesSearch && (!status || item.status === status)
    })
  }, [data, language, search, status])
  const counts = useMemo(() => ({
    available: data.filter((item) => item.status === 'available').length,
    low_stock: data.filter((item) => item.status === 'low_stock').length,
    out_of_stock: data.filter((item) => item.status === 'out_of_stock').length,
  }), [data])
  const dir = getLanguageDirection(language)

  if (!isAuthorized) return <main dir={dir} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">{text('لا تملك صلاحية الاطلاع على المخزون.', 'You do not have permission to view inventory.')}</main>

  return <main dir={dir} className="mx-auto min-h-full w-full max-w-[1600px] space-y-6 pb-10 text-slate-800">
    <PageHeader
      section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')}
      current={text('المخزون', 'Inventory')}
      title={text('المخزون وقطع الغيار', 'Inventory & spare parts')}
      description={text('تابع كميات قطع الغيار وحالتها في مستشفاك.', 'Monitor spare part quantities and stock status in your hospital.')}
      actions={<Link to="/inventory/parts" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50] transition-colors hover:bg-slate-50"><Package size={16} aria-hidden="true" />{text('قائمة قطع الغيار', 'Spare parts list')}</Link>}
    />

    <nav aria-label={text('أقسام المخزون', 'Inventory sections')} className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
      <Link to="/inventory" aria-current="page" className="rounded-lg bg-[#e8f8f6] px-3 py-2 text-sm font-bold text-[#0e7560]">{text('حالة المخزون', 'Stock status')}</Link>
      <Link to="/inventory/parts" className="rounded-lg px-3 py-2 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100">{text('قطع الغيار', 'Spare parts')}</Link>
    </nav>

    <section aria-label={text('ملخص حالة المخزون', 'Inventory status summary')} className="grid gap-3 sm:grid-cols-3">
      <SummaryCard title={text('أصناف متوفرة', 'In stock')} count={loading || error ? '—' : counts.available} tone="border-emerald-100 text-emerald-700" icon={CircleCheck} />
      <SummaryCard title={text('أصناف منخفضة المخزون', 'Low stock')} count={loading || error ? '—' : counts.low_stock} tone="border-amber-100 text-amber-700" icon={TriangleAlert} />
      <SummaryCard title={text('أصناف نفد مخزونها', 'Out of stock')} count={loading || error ? '—' : counts.out_of_stock} tone="border-rose-100 text-rose-700" icon={CircleX} />
    </section>

    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.03]">
      <div className="border-b border-slate-100 p-4 sm:p-5">
        <div><h2 className="text-base font-extrabold text-[#173b50]">{text('تفاصيل المخزون', 'Inventory details')}</h2><p className="mt-1 text-sm leading-6 text-slate-500">{text('تتحدث الكميات عند تسجيل قطع الغيار أو تصحيح استخدامها في سجلات الصيانة.', 'Quantities update automatically when spare parts are recorded or corrected in maintenance records.')}</p></div>
        <div className="mt-4 grid min-w-0 gap-3 sm:grid-cols-2">
          <label className="relative min-w-0"><span className="sr-only">{text('البحث عن قطعة', 'Search part')}</span><Search size={18} aria-hidden="true" className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={text('ابحث باسم القطعة أو رقمها', 'Search by part name or number')} className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white ps-9 pe-3 text-sm outline-none transition focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10" /></label>
          <label className="min-w-0"><span className="sr-only">{text('حالة المخزون', 'Stock status')}</span><select value={status} onChange={(event) => setStatus(event.target.value as InventoryStockStatus | '')} className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10"><option value="">{text('كل الحالات', 'All statuses')}</option><option value="available">{displayInventoryStatus('available', language)}</option><option value="low_stock">{displayInventoryStatus('low_stock', language)}</option><option value="out_of_stock">{displayInventoryStatus('out_of_stock', language)}</option></select></label>
        </div>
      </div>
      {loading ? <LoadingState label={text('جارٍ تحميل بيانات المخزون...', 'Loading inventory data...')} />
        : error ? <div role="alert" className="flex flex-wrap items-center justify-between gap-3 p-5 text-sm text-rose-800"><span>{error}</span><button type="button" onClick={retry} className="font-bold underline">{text('إعادة المحاولة', 'Retry')}</button></div>
          : filtered.length === 0 ? <div className="p-8 text-center"><Package size={24} className="mx-auto mb-2 text-slate-400" aria-hidden="true" /><p className="text-sm font-bold text-slate-700">{data.length ? text('لا توجد نتائج مطابقة للبحث أو الحالة المحددة.', 'No items match your search or selected status.') : text('لا توجد بيانات مخزون مسجلة في مستشفاك.', 'No inventory items registered in your hospital.')}</p>{(search || status) && <button type="button" onClick={() => { setSearch(''); setStatus('') }} className="mt-3 text-sm font-bold text-[#0e7560] underline">{text('مسح البحث والفلتر', 'Clear search & filter')}</button>}</div>
            : <>
              <div className="hidden overflow-x-auto xl:block"><table className="w-full min-w-[650px] text-start"><thead className="bg-slate-50 text-xs font-bold text-slate-600"><tr><th className="px-5 py-3">{text('القطعة ورقمها', 'Part & number')}</th><th className="px-5 py-3">{text('الكمية المتاحة', 'Available qty')}</th><th className="px-5 py-3">{text('الحد الأدنى للمخزون', 'Min. stock')}</th><th className="px-5 py-3">{text('حالة المخزون', 'Stock status')}</th></tr></thead><tbody>{filtered.map((item) => <InventoryRow key={`${item.hospital_id}:${item.part.id}`} item={item} />)}</tbody></table></div>
              <ul className="grid gap-3 p-3 xl:hidden">{filtered.map((item) => <InventoryCard key={`${item.hospital_id}:${item.part.id}`} item={item} />)}</ul>
            </>}
      {!loading && !error && filtered.length > 0 && <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">{text(`عدد الأصناف المعروضة: ${filtered.length}`, `Displayed items: ${filtered.length}`)}</p>}
    </section>
  </main>
}
