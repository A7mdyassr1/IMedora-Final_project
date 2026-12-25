import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CircleX, Coins, LayoutGrid, Package, Plus, Rows3, Search, Tag, TriangleAlert, Wrench } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable, { type Column } from '../../../components/ui/DataTable'
import ReportButton from '../../../components/ui/ReportButton'
import SummaryCard from '../../../components/ui/SummaryCard'
import { Card, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useDebounced } from '../../../hooks/useDebounced'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayHospitalName, displayInventoryStatus, displayPart } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import type { InventoryStockStatus, StockRow } from '../../../types/inventory.types'
import { formatMoney, formatNumber } from '../../../utils/format'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, Money, NoInventoryAccess, PartLabel, PartPhoto, StockStatus } from '../components/bits'
import { InventoryQuantity, Num } from '../components/InventoryUnitDisplay'
import PartFormDialog from '../components/PartFormDialog'
import { CATEGORIES, categoryText, place } from '../labels'

const PAGE_SIZE = 12
const STATUSES: InventoryStockStatus[] = ['available', 'low_stock', 'out_of_stock']
const VIEW_KEY = 'imedora.inventory.view'

function StockCard({ row, showHospital }: { row: StockRow; showHospital: boolean }) {
  const { language, text } = useLanguage()
  const facts: [string, React.ReactNode][] = [
    [text('المتاح', 'On hand'), <InventoryQuantity key="q" quantity={row.quantity_on_hand} unit={row.part.unit} />],
    [text('الحد الأدنى', 'Minimum'), <Num key="m" value={row.reorder_threshold} />],
    ...(row.prices_hidden ? [] : [[text('متوسط التكلفة', 'Average cost'), <Money key="a" value={row.average_cost} />], [text('القيمة', 'Value'), <Money key="v" value={row.value} />]] as [string, React.ReactNode][]),
  ]
  return (
    <li className="min-w-0"><Link to={`/inventory/parts/${row.part.id}?hospital=${row.hospital.id}`} className="flex h-full flex-col rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-teal-300 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700">
      <span className="flex items-start gap-3"><PartPhoto part={row.part} size="h-20 w-20" icon={32} /><span className="min-w-0 flex-1"><span className="block break-words text-sm font-extrabold text-[#173b50]">{displayPart(row.part, language)}</span><span className="block text-xs text-slate-500"><bdi dir="ltr">{row.part.part_number}</bdi></span><span className="mt-1.5 block"><StockStatus status={row.status} /></span></span></span>
      <span className="mt-4 grid grid-cols-2 gap-3 text-xs">{facts.map(([label, value]) => <span key={label} className="min-w-0"><span className="block text-slate-500">{label}</span><span className="mt-0.5 block font-bold text-slate-800">{value}</span></span>)}</span>
      <span className="mt-auto pt-3 text-xs text-slate-500">{categoryText(row.part.category, language)}{place(row) && <> · <bdi>{place(row)}</bdi></>}{showHospital && ` · ${displayHospitalName(row.hospital.name, language)}`}</span>
    </Link></li>
  )
}

export default function InventoryPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const pick = (key: string) => params.get(key) ?? ''
  const [search, setSearch] = useState(pick('q')), [where, setWhere] = useState(pick('place'))
  const q = useDebounced(search), place_ = useDebounced(where)
  const [view, setView] = useState(() => localStorage.getItem(VIEW_KEY) === 'table' ? 'table' : 'cards')
  const [adding, setAdding] = useState(false)
  const allowed = Boolean(user && canReadMaintenance(user.role)), manages = Boolean(user && canManage(user.role)), admin = user?.role === 'admin'
  const status = pick('status'), unpriced = manages && pick('unpriced') === '1', page = Number(pick('page')) || 1, sort = pick('sort') || 'part_name:asc'
  const common = { q, place: place_, category: pick('category'), manufacturer_id: pick('manufacturer'), hospital_id: pick('hospital') }
  const filters = { ...common, status, unpriced: unpriced || undefined }
  const key = JSON.stringify(common), fullKey = JSON.stringify(filters)
  const [sortBy, order] = sort.split(':')
  const list = useLoad(allowed ? `${fullKey}|${sort}|${page}` : null, () => stockService.list({ ...filters, sort: sortBy, order, page, page_size: PAGE_SIZE }), ['inventory', 'maintenance'])
  // The cards describe the stock behind the filters; the total row describes exactly the list shown.
  const base = useLoad(allowed ? key : null, () => stockService.summary(common), ['inventory', 'maintenance'])
  const narrowed = Boolean(status || unpriced)
  const exact = useLoad(allowed && narrowed ? fullKey : null, () => stockService.summary(filters), ['inventory', 'maintenance'])
  const total = narrowed ? exact.data : base.data
  const manufacturers = useLoad(allowed ? 'manufacturers' : null, referenceService.manufacturers)
  const hospitals = useLoad(allowed && admin ? 'hospitals' : null, referenceService.hospitals)
  if (!allowed) return <NoInventoryAccess />

  function set(changes: Record<string, string>) {
    setParams((old) => { const next = new URLSearchParams(old); if (!('page' in changes)) next.delete('page'); for (const [k, v] of Object.entries(changes)) { if (v) next.set(k, v); else next.delete(k) } return next }, { replace: true })
  }
  const choose = (next: 'cards' | 'table') => { setView(next); localStorage.setItem(VIEW_KEY, next) }
  const s = base.data, prices = s ? !s.prices_hidden : manages
  const number = (value: number | null | undefined) => value === undefined || value === null ? '—' : formatNumber(value, language)
  const filtered = Boolean(narrowed || Object.values(common).some(Boolean))
  const columns: (Column<StockRow> | false)[] = [
    { key: 'part', label: text('القطعة', 'Part'), heading: true, render: (r) => <Link to={`/inventory/parts/${r.part.id}?hospital=${r.hospital.id}`} className="block hover:underline"><PartLabel part={r.part} /></Link> },
    { key: 'category', label: text('الفئة', 'Category'), render: (r) => categoryText(r.part.category, language) },
    admin && { key: 'hospital', label: text('المستشفى', 'Hospital'), render: (r) => displayHospitalName(r.hospital.name, language) },
    { key: 'place', label: text('المكان', 'Place'), render: (r) => <bdi>{place(r) || '—'}</bdi> },
    { key: 'status', label: text('الحالة', 'Status'), render: (r) => <StockStatus status={r.status} /> },
    { key: 'quantity', label: text('المتاح', 'On hand'), end: true, render: (r) => <strong><InventoryQuantity quantity={r.quantity_on_hand} unit={r.part.unit} /></strong> },
    { key: 'minimum', label: text('الحد الأدنى', 'Minimum'), end: true, render: (r) => <Num value={r.reorder_threshold} /> },
    prices && { key: 'average', label: text('متوسط التكلفة', 'Average cost'), end: true, render: (r) => <Money value={r.average_cost} /> },
    prices && { key: 'value', label: text('القيمة', 'Value'), end: true, render: (r) => <strong><Money value={r.value} /></strong> },
  ]
  const shownColumns = columns.filter((c) => c !== false)
  const unpricedNote = Boolean(total?.unpriced) && text(`أصناف بدون سعر غير داخلة في القيمة: ${number(total?.unpriced)}`, `Parts without a price, not included in the value: ${total?.unpriced}`)

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')} current={text('المخزون', 'Inventory')} title={text('المخزون وقطع الغيار', 'Inventory & spare parts')}
        description={text('تابع كميات قطع الغيار وأماكنها وقيمتها.', 'Follow spare part quantities, places and value.')}
        actions={<div className="flex flex-wrap gap-2"><ReportButton type="inventory_stock" title={text('قائمة المخزون', 'Stock list')} excel filters={{ search: q, place: place_, category: common.category, manufacturer_id: common.manufacturer_id, hospital_id: common.hospital_id, stock_status: status, unpriced }} />{manages && <button type="button" className={primaryButton} onClick={() => setAdding(true)}><Plus size={18} aria-hidden="true" />{text('قطعة جديدة', 'New part')}</button>}</div>} />
      <InventoryNav />
      <section aria-label={text('ملخص المخزون', 'Stock summary')} className={`grid grid-cols-2 gap-3 ${prices ? 'lg:grid-cols-3 2xl:grid-cols-6' : 'lg:grid-cols-3'}`}>
        {prices && <SummaryCard small className="col-span-2 lg:col-span-1" label={text('قيمة المخزون', 'Stock value')} value={s ? formatMoney(s.total_value, s.currency, language) : '—'} hint={s?.unpriced ? text('لا تشمل الأصناف بدون سعر', 'Parts without a price are not included') : undefined} icon={Coins} tone="teal" />}
        <SummaryCard className={prices ? '' : 'col-span-2 lg:col-span-1'} label={text('عدد الأصناف', 'Parts')} value={number(s?.parts)} icon={Package} tone="slate" active={!narrowed} onClick={() => set({ status: '', unpriced: '' })} />
        <SummaryCard label={text('مخزون منخفض', 'Low stock')} value={number(s?.low_stock)} icon={TriangleAlert} tone="amber" active={status === 'low_stock'} onClick={() => set({ status: status === 'low_stock' ? '' : 'low_stock', unpriced: '' })} />
        <SummaryCard label={text('نفد المخزون', 'Out of stock')} value={number(s?.out_of_stock)} icon={CircleX} tone="rose" active={status === 'out_of_stock'} onClick={() => set({ status: status === 'out_of_stock' ? '' : 'out_of_stock', unpriced: '' })} />
        {prices && <SummaryCard label={text('بدون سعر', 'Without a price')} value={number(s?.unpriced)} icon={Tag} tone="amber" active={unpriced} onClick={() => set({ unpriced: unpriced ? '' : '1', status: '' })} />}
        {prices && <SummaryCard small className="col-span-2 lg:col-span-1" label={text('المستخدم هذا الشهر', 'Used this month')} value={s ? formatMoney(s.used_value_this_month, s.currency, language) : '—'} icon={Wrench} tone="sky" />}
      </section>
      <Card>
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-2 xl:grid-cols-4">
          <label className="relative block"><Search size={16} aria-hidden="true" className="absolute start-3 top-3 text-slate-400" /><input type="search" value={search} onChange={(e) => { setSearch(e.target.value); if (page > 1) set({}) }} placeholder={text('ابحث باسم القطعة أو رقمها', 'Search by part name or number')} aria-label={text('بحث في المخزون', 'Search stock')} className={`${filterClass} ps-9`} /></label>
          <select aria-label={text('الفئة', 'Category')} value={common.category} onChange={(e) => set({ category: e.target.value })} className={filterClass}><option value="">{text('كل الفئات', 'All categories')}</option>{CATEGORIES.map((c) => <option key={c} value={c}>{categoryText(c, language)}</option>)}</select>
          <select aria-label={text('الشركة المصنعة', 'Manufacturer')} value={common.manufacturer_id} onChange={(e) => set({ manufacturer: e.target.value })} className={filterClass}><option value="">{text('كل الشركات المصنعة', 'All manufacturers')}</option>{manufacturers.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
          <select aria-label={text('الحالة', 'Status')} value={status} onChange={(e) => set({ status: e.target.value })} className={filterClass}><option value="">{text('كل الحالات', 'All statuses')}</option>{STATUSES.map((id) => <option key={id} value={id}>{displayInventoryStatus(id, language)}</option>)}</select>
          <input type="search" value={where} onChange={(e) => { setWhere(e.target.value); if (page > 1) set({}) }} placeholder={text('المخزن أو الرف أو الصندوق', 'Store, shelf or bin')} aria-label={text('مكان التخزين', 'Storage place')} className={filterClass} />
          {admin && <select aria-label={text('المستشفى', 'Hospital')} value={common.hospital_id} onChange={(e) => set({ hospital: e.target.value })} className={filterClass}><option value="">{text('كل المستشفيات', 'All hospitals')}</option>{hospitals.data?.map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select>}
          <select aria-label={text('الترتيب', 'Sort')} value={sort} onChange={(e) => set({ sort: e.target.value })} className={filterClass}>
            <option value="part_name:asc">{text('الاسم', 'Name')}</option><option value="part_number:asc">{text('رقم القطعة', 'Part number')}</option><option value="quantity_on_hand:asc">{text('الأقل كمية', 'Lowest quantity')}</option><option value="quantity_on_hand:desc">{text('الأكثر كمية', 'Highest quantity')}</option><option value="updated_at:desc">{text('الأحدث تغييرًا', 'Last changed')}</option>
            {prices && <><option value="value:desc">{text('الأعلى قيمة', 'Highest value')}</option><option value="average_cost:desc">{text('الأعلى تكلفة', 'Highest cost')}</option></>}
          </select>
          <div role="group" aria-label={text('طريقة العرض', 'View')} className="flex gap-2">{([['cards', LayoutGrid, text('بطاقات', 'Cards')], ['table', Rows3, text('جدول', 'Table')]] as const).map(([id, Icon, label]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => choose(id)} className={`inline-flex min-h-10 flex-1 items-center justify-center gap-2 rounded-lg border px-3 text-sm font-bold ${view === id ? 'border-teal-700 bg-teal-50 text-teal-800' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}><Icon size={16} aria-hidden="true" />{label}</button>)}</div>
        </div>
        {list.loading && !list.data ? <LoadingState label={text('جارٍ تحميل المخزون...', 'Loading stock...')} count={5} />
          : list.error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={list.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(list.error, language)}</Notice></div>
          : !list.data?.total ? <EmptyState icon={<Package size={20} />} title={filtered ? text('لا توجد قطع مطابقة', 'No matching parts') : text('لا يوجد مخزون مسجل بعد', 'No stock recorded yet')} hint={!filtered && manages ? text('أضف قطعة جديدة ثم أضفها إلى مخزون المستشفى.', 'Add a part, then add it to the hospital’s stock.') : undefined} action={filtered && <button type="button" className={secondaryButton} onClick={() => { setSearch(''); setWhere(''); setParams({}, { replace: true }) }}>{text('مسح الفلاتر', 'Clear filters')}</button>} />
          : <>
            {view === 'cards' ? <ul className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">{list.data.items.map((r) => <StockCard key={r.id} row={r} showHospital={admin} />)}</ul>
              : <DataTable label={text('المخزون', 'Stock')} columns={shownColumns} rows={list.data.items} rowKey={(r) => r.id} />}
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 border-t-2 border-slate-200 bg-slate-50 px-4 py-3 text-sm font-bold text-[#173b50]" aria-label={text('إجمالي القائمة', 'List totals')} role="group">
              <span>{text('إجمالي القائمة كلها', 'Total of the whole list')}: {number(total?.parts)} {text('صنف', 'parts')}</span>
              {prices && <span>{text('القيمة', 'Value')}: {total ? formatMoney(total.total_value, total.currency, language) : '—'}{unpricedNote && <span className="block text-xs font-normal text-slate-500">{unpricedNote}</span>}</span>}
            </div>
            <div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={list.data.total} onChange={(next) => set({ page: String(next) })} /></div>
          </>}
      </Card>
      {adding && <PartFormDialog onClose={() => setAdding(false)} onSaved={(part) => navigate(`/inventory/parts/${part.id}`)} />}
    </main>
  )
}
