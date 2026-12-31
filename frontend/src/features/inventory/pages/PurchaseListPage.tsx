import { useSearchParams, Link } from 'react-router-dom'
import { ShoppingCart } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable from '../../../components/ui/DataTable'
import ReportButton from '../../../components/ui/ReportButton'
import { Card, EmptyState, Notice } from '../../../components/ui/form'
import { filterClass, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayHospitalName } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import { formatMoney, formatNumber } from '../../../utils/format'
import { canCorrectMaintenanceRecord as canManage } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, Money, NoInventoryAccess, PartLabel, StockStatus } from '../components/bits'
import { InventoryQuantity, Num } from '../components/InventoryUnitDisplay'
import { CATEGORIES, categoryText } from '../labels'

/** Parts at or below their minimum, how many to buy and what that costs. */
export default function PurchaseListPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const allowed = Boolean(user && canManage(user.role)), admin = user?.role === 'admin'
  const filters = { hospital_id: params.get('hospital') ?? '', category: params.get('category') ?? '', manufacturer_id: params.get('manufacturer') ?? '' }
  const list = useLoad(allowed ? JSON.stringify(filters) : null, () => stockService.purchaseList(filters), ['inventory', 'maintenance'])
  const hospitals = useLoad(allowed && admin ? 'hospitals' : null, referenceService.hospitals)
  const manufacturers = useLoad(allowed ? 'manufacturers' : null, referenceService.manufacturers)
  if (!allowed) return <NoInventoryAccess managersOnly />
  const set = (key: string, value: string) => setParams((old) => { const next = new URLSearchParams(old); if (value) next.set(key, value); else next.delete(key); return next }, { replace: true })
  const d = list.data
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('المخزون وقطع الغيار', 'Inventory & spare parts')} current={text('قائمة الشراء', 'Purchase list')} title={text('قائمة الشراء', 'Purchase list')}
        description={text('القطع التي وصلت إلى الحد الأدنى أو أقل. الكمية المقترحة هي المستهدف ناقص المتاح.', 'Parts at or below their minimum. The suggested quantity is the target minus the stock on hand.')}
        actions={<ReportButton type="purchase_list" title={text('قائمة الشراء', 'Purchase list')} excel filters={filters} />} />
      <InventoryNav />
      <Card>
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-3">
          <select aria-label={text('الفئة', 'Category')} value={filters.category} onChange={(e) => set('category', e.target.value)} className={filterClass}><option value="">{text('كل الفئات', 'All categories')}</option>{CATEGORIES.map((c) => <option key={c} value={c}>{categoryText(c, language)}</option>)}</select>
          <select aria-label={text('الشركة المصنعة', 'Manufacturer')} value={filters.manufacturer_id} onChange={(e) => set('manufacturer', e.target.value)} className={filterClass}><option value="">{text('كل الشركات المصنعة', 'All manufacturers')}</option>{manufacturers.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
          {admin && <select aria-label={text('المستشفى', 'Hospital')} value={filters.hospital_id} onChange={(e) => set('hospital', e.target.value)} className={filterClass}><option value="">{text('كل المستشفيات', 'All hospitals')}</option>{hospitals.data?.map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select>}
        </div>
        {list.error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={list.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(list.error, language)}</Notice></div>
          : !d ? <LoadingState label={text('جارٍ تحميل القائمة...', 'Loading the list...')} count={5} />
          : !d.items.length ? <EmptyState icon={<ShoppingCart size={20} />} title={text('لا توجد قطع تحتاج إلى شراء', 'Nothing needs to be bought')} hint={text('تظهر القطعة هنا عندما تصل إلى حدها الأدنى.', 'A part appears here when it reaches its minimum.')} />
          : <>
            <DataTable label={text('قائمة الشراء', 'Purchase list')} rows={d.items} rowKey={(l) => l.inventory.id} columns={[
              { key: 'part', label: text('القطعة', 'Part'), heading: true, render: (l) => <Link to={`/inventory/parts/${l.inventory.part.id}?hospital=${l.inventory.hospital.id}`} className="block hover:underline"><PartLabel part={l.inventory.part} extra={admin && ` · ${displayHospitalName(l.inventory.hospital.name, language)}`} /></Link> },
              { key: 'status', label: text('الحالة', 'Status'), render: (l) => <StockStatus status={l.inventory.status} /> },
              { key: 'have', label: text('المتاح', 'On hand'), end: true, render: (l) => <Num value={l.inventory.quantity_on_hand} /> },
              { key: 'minimum', label: text('الحد الأدنى', 'Minimum'), end: true, render: (l) => <Num value={l.inventory.reorder_threshold} /> },
              { key: 'target', label: text('المستهدف', 'Target'), end: true, render: (l) => <Num value={l.inventory.target_quantity} /> },
              { key: 'buy', label: text('الكمية المقترحة', 'Suggested quantity'), end: true, render: (l) => l.suggested_quantity === null ? <span className="text-amber-800">{text('حدد المستهدف', 'Set a target')}</span> : <strong><InventoryQuantity quantity={l.suggested_quantity} unit={l.inventory.part.unit} /></strong> },
              { key: 'price', label: text('السعر المتوقع', 'Expected price'), end: true, render: (l) => <span><Money value={l.expected_price} />{l.price_source && <span className="block text-xs text-slate-500">{l.price_source === 'target' ? text('السعر المستهدف', 'Target price') : text('آخر سعر شراء', 'Last purchase')}</span>}</span> },
              { key: 'total', label: text('الإجمالي', 'Total'), end: true, render: (l) => l.line_total === null ? '—' : <strong><Money value={l.line_total} /></strong> },
            ]} />
            <div className="flex flex-wrap items-center justify-between gap-3 border-t-2 border-slate-200 bg-slate-50 px-4 py-3 text-sm font-bold text-[#173b50]">
              <span>{text('الإجمالي المتوقع', 'Expected total')}: {formatMoney(d.total ?? '0', d.currency, language)}</span>
              {(d.without_price > 0 || d.without_target > 0) && <span className="text-xs font-normal text-slate-500">{text(`غير داخلة في الإجمالي: ${formatNumber(d.without_price, language)} بدون سعر، ${formatNumber(d.without_target, language)} بدون كمية مستهدفة`, `Not included: ${d.without_price} without a price, ${d.without_target} without a target`)}</span>}
            </div>
          </>}
      </Card>
    </main>
  )
}
