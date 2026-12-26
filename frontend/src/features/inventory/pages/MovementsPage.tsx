import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ArrowLeftRight, Search } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import ReportButton from '../../../components/ui/ReportButton'
import { Card, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useDebounced } from '../../../hooks/useDebounced'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayHospitalName } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import { canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, NoInventoryAccess } from '../components/bits'
import MovementsTable from '../components/MovementsTable'
import { MOVEMENT_KINDS, movementText } from '../labels'

const PAGE_SIZE = 15
/** A calendar day of this device as a moment; `next` = the day after, for an end that is included. */
const moment = (day: string, next = 0) => { if (!day) return undefined; const [y, m, d] = day.split('-').map(Number); return new Date(y, m - 1, d + next).toISOString() }

export default function MovementsPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const pick = (key: string) => params.get(key) ?? ''
  const [search, setSearch] = useState(pick('q'))
  const q = useDebounced(search)
  const allowed = Boolean(user && canReadMaintenance(user.role)), admin = user?.role === 'admin'
  const kind = pick('kind'), hospital_id = pick('hospital'), from = pick('from'), to = pick('to'), page = Number(pick('page')) || 1
  const wrong = Boolean(from && to && from > to)
  const list = useLoad(allowed && !wrong ? JSON.stringify([q, kind, hospital_id, from, to, page]) : null, () => stockService.movements({ q, kind: kind ? [kind] : undefined, hospital_id, created_from: moment(from), created_to: moment(to, 1), page, page_size: PAGE_SIZE }), ['inventory', 'maintenance'])
  const hospitals = useLoad(allowed && admin ? 'hospitals' : null, referenceService.hospitals)
  if (!allowed) return <NoInventoryAccess />
  function set(key: string, value: string) {
    setParams((old) => { const next = new URLSearchParams(old); if (key !== 'page') next.delete('page'); if (value) next.set(key, value); else next.delete(key); return next }, { replace: true })
  }
  const filtered = Boolean(q || kind || hospital_id || from || to)
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('المخزون وقطع الغيار', 'Inventory & spare parts')} current={text('الحركات', 'Movements')} title={text('حركات المخزون', 'Stock movements')}
        description={text('كل ما دخل المخزون أو خرج منه. لا يمكن تعديل الحركات أو حذفها.', 'Everything that came in or went out. Movements cannot be changed or deleted.')}
        actions={!wrong && <ReportButton type="stock_movements" title={text('حركات المخزون', 'Stock movements')} excel filters={{ search: q, movement_kind: kind ? [kind] : undefined, hospital_id, date_from: from, date_to: to }} />} />
      <InventoryNav />
      <Card>
        <div className="grid items-end gap-3 border-b border-slate-100 p-4 sm:grid-cols-2 xl:grid-cols-5">
          <label className="relative block"><Search size={16} aria-hidden="true" className="absolute start-3 top-3 text-slate-400" /><input type="search" value={search} onChange={(e) => { setSearch(e.target.value); if (page > 1) set('page', '') }} placeholder={text('ابحث باسم القطعة أو رقمها', 'Search by part name or number')} aria-label={text('بحث في الحركات', 'Search movements')} className={`${filterClass} ps-9`} /></label>
          <select aria-label={text('نوع الحركة', 'Movement type')} value={kind} onChange={(e) => set('kind', e.target.value)} className={filterClass}><option value="">{text('كل الحركات', 'All movements')}</option>{MOVEMENT_KINDS.map((k) => <option key={k} value={k}>{movementText(k, language)}</option>)}</select>
          {admin && <select aria-label={text('المستشفى', 'Hospital')} value={hospital_id} onChange={(e) => set('hospital', e.target.value)} className={filterClass}><option value="">{text('كل المستشفيات', 'All hospitals')}</option>{hospitals.data?.map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select>}
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-600"><span className="w-8 shrink-0">{text('من', 'From')}</span><input type="date" value={from} max={to || undefined} onChange={(e) => set('from', e.target.value)} className={filterClass} /></label>
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-600"><span className="w-8 shrink-0">{text('إلى', 'To')}</span><input type="date" value={to} min={from || undefined} onChange={(e) => set('to', e.target.value)} className={filterClass} /></label>
        </div>
        {wrong ? <div className="p-5"><Notice tone="error">{text('تاريخ البداية بعد تاريخ النهاية.', 'The start date is after the end date.')}</Notice></div>
          : list.error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={list.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(list.error, language)}</Notice></div>
          : !list.data ? <LoadingState label={text('جارٍ تحميل الحركات...', 'Loading movements...')} count={5} />
          : !list.data.total ? <EmptyState icon={<ArrowLeftRight size={20} />} title={filtered ? text('لا توجد حركات مطابقة', 'No matching movements') : text('لا توجد حركات بعد', 'No movements yet')} action={filtered && <button type="button" className={secondaryButton} onClick={() => { setSearch(''); setParams({}, { replace: true }) }}>{text('مسح الفلاتر', 'Clear filters')}</button>} />
          : <><MovementsTable movements={list.data.items} showPart showHospital={admin} /><div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={list.data.total} onChange={(next) => set('page', String(next))} /></div></>}
      </Card>
    </main>
  )
}
