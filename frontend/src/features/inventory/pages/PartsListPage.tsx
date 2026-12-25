import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Package, Plus, Search } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable from '../../../components/ui/DataTable'
import { Card, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useDebounced } from '../../../hooks/useDebounced'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, NoInventoryAccess, PartLabel } from '../components/bits'
import { InventoryUnitLabel } from '../components/InventoryUnitDisplay'
import PartFormDialog from '../components/PartFormDialog'
import { CATEGORIES, categoryText } from '../labels'

const PAGE_SIZE = 12

/** The catalog all hospitals share: what a part is, not how many there are. */
export default function PartsListPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const pick = (key: string) => params.get(key) ?? ''
  const [search, setSearch] = useState(pick('q'))
  const q = useDebounced(search)
  const [adding, setAdding] = useState(false)
  const allowed = Boolean(user && canReadMaintenance(user.role)), manages = Boolean(user && canManage(user.role))
  const category = pick('category'), manufacturer_id = pick('manufacturer'), state = pick('state') || 'active', page = Number(pick('page')) || 1
  const filters = { q, category, manufacturer_id, is_active: state === 'all' ? undefined : state === 'active' }
  const list = useLoad(allowed ? `${JSON.stringify(filters)}|${page}` : null, () => stockService.parts({ ...filters, page, page_size: PAGE_SIZE }), ['inventory'])
  const manufacturers = useLoad(allowed ? 'manufacturers' : null, referenceService.manufacturers)
  if (!allowed) return <NoInventoryAccess />
  function set(key: string, value: string) {
    setParams((old) => { const next = new URLSearchParams(old); if (key !== 'page') next.delete('page'); if (value) next.set(key, value); else next.delete(key); return next }, { replace: true })
  }
  const filtered = Boolean(q || category || manufacturer_id || state !== 'active')
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('المخزون وقطع الغيار', 'Inventory & spare parts')} current={text('دليل القطع', 'Parts catalog')} title={text('دليل قطع الغيار', 'Spare parts catalog')}
        description={text('بيانات القطع وصورها والأجهزة المتوافقة، مشتركة بين المستشفيات.', 'Part details, photos and compatible devices, shared by all hospitals.')}
        actions={manages && <button type="button" className={primaryButton} onClick={() => setAdding(true)}><Plus size={18} aria-hidden="true" />{text('قطعة جديدة', 'New part')}</button>} />
      <InventoryNav />
      <Card>
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_repeat(3,minmax(0,1fr))]">
          <label className="relative block"><Search size={16} aria-hidden="true" className="absolute start-3 top-3 text-slate-400" /><input type="search" value={search} onChange={(e) => { setSearch(e.target.value); if (page > 1) set('page', '') }} placeholder={text('ابحث باسم القطعة أو رقمها', 'Search by part name or number')} aria-label={text('بحث في القطع', 'Search parts')} className={`${filterClass} ps-9`} /></label>
          <select aria-label={text('الفئة', 'Category')} value={category} onChange={(e) => set('category', e.target.value)} className={filterClass}><option value="">{text('كل الفئات', 'All categories')}</option>{CATEGORIES.map((c) => <option key={c} value={c}>{categoryText(c, language)}</option>)}</select>
          <select aria-label={text('الشركة المصنعة', 'Manufacturer')} value={manufacturer_id} onChange={(e) => set('manufacturer', e.target.value)} className={filterClass}><option value="">{text('كل الشركات المصنعة', 'All manufacturers')}</option>{manufacturers.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
          <select aria-label={text('الأرشيف', 'Archive')} value={state} onChange={(e) => set('state', e.target.value === 'active' ? '' : e.target.value)} className={filterClass}><option value="active">{text('القطع النشطة', 'Active parts')}</option><option value="archived">{text('القطع المؤرشفة', 'Archived parts')}</option><option value="all">{text('الكل', 'All')}</option></select>
        </div>
        {list.loading && !list.data ? <LoadingState label={text('جارٍ تحميل القطع...', 'Loading parts...')} count={5} />
          : list.error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={list.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(list.error, language)}</Notice></div>
          : !list.data?.total ? <EmptyState icon={<Package size={20} />} title={filtered ? text('لا توجد قطع مطابقة', 'No matching parts') : text('لا توجد قطع بعد', 'No parts yet')} action={filtered && <button type="button" className={secondaryButton} onClick={() => { setSearch(''); setParams({}, { replace: true }) }}>{text('مسح الفلاتر', 'Clear filters')}</button>} />
          : <>
            <DataTable label={text('قطع الغيار', 'Spare parts')} rows={list.data.items} rowKey={(p) => p.id} columns={[
              { key: 'part', label: text('القطعة', 'Part'), heading: true, render: (p) => <Link to={`/inventory/parts/${p.id}`} className="block hover:underline"><PartLabel part={p} /></Link> },
              { key: 'category', label: text('الفئة', 'Category'), render: (p) => categoryText(p.category, language) },
              { key: 'manufacturer', label: text('الشركة المصنعة', 'Manufacturer'), render: (p) => p.manufacturer?.name ?? '—' },
              { key: 'models', label: text('الأجهزة المتوافقة', 'Compatible devices'), render: (p) => p.device_models.length ? <bdi>{p.device_models.slice(0, 2).map((m) => m.name).join(', ')}{p.device_models.length > 2 && ` +${p.device_models.length - 2}`}</bdi> : '—' },
              { key: 'unit', label: text('الوحدة', 'Unit'), render: (p) => <InventoryUnitLabel unit={p.unit} /> },
            ]} />
            <div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={list.data.total} onChange={(next) => set('page', String(next))} /></div>
          </>}
      </Card>
      {adding && <PartFormDialog onClose={() => setAdding(false)} onSaved={(part) => navigate(`/inventory/parts/${part.id}`)} />}
    </main>
  )
}
