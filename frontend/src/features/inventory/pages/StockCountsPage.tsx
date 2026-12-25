import { Link, useSearchParams } from 'react-router-dom'
import { ClipboardList, Plus } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable from '../../../components/ui/DataTable'
import { Card, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayHospitalName } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import type { StockCount } from '../../../types/inventory.types'
import { formatMoment } from '../../../utils/format'
import { canCorrectMaintenanceRecord as canManage } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, Money, NoInventoryAccess } from '../components/bits'
import { Num } from '../components/InventoryUnitDisplay'
import { countColors, countText } from '../labels'

const PAGE_SIZE = 10

export default function StockCountsPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const allowed = Boolean(user && canManage(user.role))
  const status = params.get('status') ?? '', page = Number(params.get('page')) || 1
  const list = useLoad(allowed ? `${status}|${page}` : null, () => stockService.counts({ status, page, page_size: PAGE_SIZE }), ['inventory'])
  if (!allowed) return <NoInventoryAccess managersOnly />
  const start = <Link to="/inventory/counts/new" className={primaryButton}><Plus size={18} aria-hidden="true" />{text('جرد جديد', 'New count')}</Link>
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('المخزون وقطع الغيار', 'Inventory & spare parts')} current={text('الجرد', 'Stock counts')} title={text('جرد المخزون', 'Stock counts')}
        description={text('أدخل الكميات الفعلية، وراجع الفروق وقيمتها، ثم اعتمد الجرد ليُصحَّح الرصيد.', 'Enter the actual quantities, review the differences and their value, then approve to correct the stock.')} actions={start} />
      <InventoryNav />
      <Card>
        <div className="border-b border-slate-100 p-4"><select aria-label={text('الحالة', 'Status')} value={status} onChange={(e) => setParams(e.target.value ? { status: e.target.value } : {}, { replace: true })} className={`${filterClass} sm:max-w-xs`}><option value="">{text('كل الحالات', 'All statuses')}</option>{(['draft', 'approved', 'cancelled'] as const).map((s) => <option key={s} value={s}>{countText(s, language)}</option>)}</select></div>
        {list.error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={list.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(list.error, language)}</Notice></div>
          : !list.data ? <LoadingState label={text('جارٍ تحميل الجرد...', 'Loading counts...')} count={4} />
          : !list.data.total ? <EmptyState icon={<ClipboardList size={20} />} title={status ? text('لا يوجد جرد بهذه الحالة', 'No counts with this status') : text('لا يوجد جرد بعد', 'No counts yet')} />
          : <><DataTable<StockCount> label={text('الجرد', 'Stock counts')} rows={list.data.items} rowKey={(c) => c.id} columns={[
            { key: 'at', label: text('التاريخ', 'Date'), heading: true, render: (c) => <Link to={`/inventory/counts/${c.id}`} className="font-bold text-teal-800 hover:underline">{formatMoment(c.created_at, language)}</Link> },
            { key: 'hospital', label: text('المستشفى', 'Hospital'), render: (c) => displayHospitalName(c.hospital.name, language) },
            { key: 'status', label: text('الحالة', 'Status'), render: (c) => <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-bold ${countColors[c.status]}`}>{countText(c.status, language)}</span> },
            { key: 'by', label: text('بواسطة', 'By'), render: (c) => c.created_by ? displayDemoPersonName(c.created_by.name, language) : '—' },
            { key: 'note', label: text('ملاحظة', 'Note'), render: (c) => <span dir="auto">{c.note ?? '—'}</span> },
            { key: 'lines', label: text('أصناف معدودة', 'Parts counted'), end: true, render: (c) => <Num value={c.lines_total} /> },
            { key: 'different', label: text('بها فرق', 'Different'), end: true, render: (c) => <Num value={c.lines_different} /> },
            { key: 'net', label: text('صافي الفرق', 'Net difference'), end: true, render: (c) => <strong><Money value={c.net_value} currency={c.currency} /></strong> },
          ]} /><div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={list.data.total} onChange={(next) => setParams({ ...(status && { status }), page: String(next) }, { replace: true })} /></div></>}
      </Card>
    </main>
  )
}
