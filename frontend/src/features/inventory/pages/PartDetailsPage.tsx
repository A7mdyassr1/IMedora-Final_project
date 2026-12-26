import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Archive, ArchiveRestore, ArrowLeftRight, Boxes, ChevronRight, CircleX, Pencil, PackageCheck, PenLine, SlidersHorizontal, Tag } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import ReportButton from '../../../components/ui/ReportButton'
import { Card, Dialog, DialogActions, EmptyState, Facts, Notice, Pager, Tabs } from '../../../components/ui/form'
import { filterClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayHospitalName, displayPart, displayPartUnitLabel } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import type { PartDetails, StockRow } from '../../../types/inventory.types'
import { canCorrectMaintenanceRecord as canManage, canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, Money, NoInventoryAccess, StockStatus } from '../components/bits'
import { InventoryQuantity, Num } from '../components/InventoryUnitDisplay'
import MovementsTable from '../components/MovementsTable'
import PartFormDialog from '../components/PartFormDialog'
import PhotosPanel from '../components/PhotosPanel'
import PriceHistory from '../components/PriceHistory'
import { CorrectDialog, OpeningCostDialog, ReceiveDialog, SettingsDialog, StockPartDialog, TransferDialog } from '../components/StockDialogs'
import { categoryText, place } from '../labels'

type Action = 'receive' | 'cost' | 'correct' | 'loss' | 'transfer' | 'settings'

function StockPanel({ row, manages, admin }: { row: StockRow; manages: boolean; admin: boolean }) {
  const { text } = useLanguage()
  const [action, setAction] = useState<Action | null>(null)
  const [message, setMessage] = useState('')
  const open = (next: Action) => { setMessage(''); setAction(next) }
  const dialog = { row, onClose: () => setAction(null), onDone: (done: string) => { setAction(null); setMessage(done) } }
  const unpriced = !row.prices_hidden && row.quantity_on_hand > 0 && row.average_cost === null
  const archived = row.part.is_active === false
  return (
    <>
      {message && <div className="px-5 pt-4"><Notice tone="success">{message}</Notice></div>}
      {unpriced && manages && <div className="px-5 pt-4"><Notice tone="warning" action={<button type="button" className={secondaryButton} onClick={() => open('cost')}><Tag size={16} aria-hidden="true" />{text('إدخال التكلفة', 'Enter the cost')}</button>}>{text('هذا الرصيد بدون سعر، لذلك لا يدخل في قيمة المخزون.', 'This stock has no price, so it is not part of the stock value.')}</Notice></div>}
      <Facts items={[
        [text('المتاح', 'On hand'), <span key="q" className="flex flex-wrap items-center gap-3 text-lg font-extrabold text-[#173b50]"><InventoryQuantity quantity={row.quantity_on_hand} unit={row.part.unit} /><StockStatus status={row.status} /></span>],
        !row.prices_hidden && [text('متوسط التكلفة', 'Average cost'), <Money key="a" value={row.average_cost} />],
        !row.prices_hidden && [text('قيمة الرصيد', 'Stock value'), <Money key="v" value={row.value} />],
        [text('الحد الأدنى', 'Minimum'), <Num key="m" value={row.reorder_threshold} />], [text('الكمية المستهدفة', 'Target quantity'), <Num key="n" value={row.target_quantity} />],
        !row.prices_hidden && [text('السعر المستهدف', 'Target price'), row.target_price ? <Money key="t" value={row.target_price} /> : null],
        [text('مكان التخزين', 'Storage place'), place(row) ? <bdi key="p">{place(row)}</bdi> : null],
      ]} />
      {manages && <div className="flex flex-wrap gap-2 border-t border-slate-100 p-5">
        <button type="button" className={primaryButton} disabled={archived} title={archived ? text('القطعة مؤرشفة', 'The part is archived') : undefined} onClick={() => open('receive')}><PackageCheck size={16} aria-hidden="true" />{text('استلام كمية', 'Receive stock')}</button>
        <button type="button" className={secondaryButton} onClick={() => open('correct')}><PenLine size={16} aria-hidden="true" />{text('تصحيح الكمية', 'Correct quantity')}</button>
        <button type="button" className={secondaryButton} disabled={!row.quantity_on_hand} onClick={() => open('loss')}><CircleX size={16} aria-hidden="true" />{text('تالف أو مفقود', 'Damage or loss')}</button>
        {admin && <button type="button" className={secondaryButton} disabled={!row.quantity_on_hand} onClick={() => open('transfer')}><ArrowLeftRight size={16} aria-hidden="true" />{text('تحويل', 'Transfer')}</button>}
        <button type="button" className={secondaryButton} onClick={() => open('settings')}><SlidersHorizontal size={16} aria-hidden="true" />{text('الحدود والمكان', 'Limits and place')}</button>
      </div>}
      {action === 'receive' && <ReceiveDialog {...dialog} onOpeningCost={() => setAction('cost')} />}
      {action === 'cost' && <OpeningCostDialog {...dialog} />}
      {(action === 'correct' || action === 'loss') && <CorrectDialog {...dialog} loss={action === 'loss'} />}
      {action === 'transfer' && <TransferDialog {...dialog} />}
      {action === 'settings' && <SettingsDialog {...dialog} />}
    </>
  )
}

function StockHistory({ row }: { row: StockRow }) {
  const { language, text } = useLanguage()
  const [tab, setTab] = useState<'movements' | 'prices'>('movements')
  const [page, setPage] = useState(1)
  const { data, error, loading, reload } = useLoad(`${row.id}|${page}`, () => stockService.movements({ inventory_id: row.id, page, page_size: 10 }), ['inventory', 'maintenance'])
  return (
    <Card>
      <div className="px-3 pt-2"><Tabs label={text('سجل القطعة', 'Part history')} value={tab} onChange={setTab} tabs={[{ id: 'movements', label: text('الحركات', 'Movements'), count: data?.total }, ...(row.prices_hidden ? [] : [{ id: 'prices' as const, label: text('سجل الأسعار', 'Price history') }])]} /></div>
      {tab === 'prices' ? <PriceHistory row={row} />
        : error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice></div>
        : loading && !data ? <LoadingState label={text('جارٍ تحميل الحركات...', 'Loading movements...')} count={4} />
        : !data?.total ? <EmptyState icon={<Boxes size={20} />} title={text('لا توجد حركات بعد', 'No movements yet')} />
        : <><MovementsTable movements={data.items} /><div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 p-4"><ReportButton type="stock_movements" title={text('حركات القطعة', 'Movements of the part')} excel period filters={{ inventory_id: row.id }} /><div className="min-w-0 flex-1"><Pager page={page} pageSize={10} total={data.total} onChange={setPage} /></div></div></>}
    </Card>
  )
}

function ArchiveDialog({ part, onClose }: { part: PartDetails; onClose: () => void }) {
  const { language, text } = useLanguage()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function save() {
    setBusy(true); setError('')
    try { await stockService.updatePart(part.id, { is_active: !part.is_active }); onClose() } catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Dialog busy={busy} onClose={onClose} title={part.is_active ? text('أرشفة القطعة؟', 'Archive the part?') : text('إعادة تنشيط القطعة؟', 'Make the part active again?')}
      description={part.is_active ? text('لن يمكن استلام كميات جديدة منها. يبقى رصيدها الحالي قابلًا للاستخدام، ويبقى سجلها محفوظًا.', 'New quantities can no longer be received. The stock on hand can still be used, and its history is kept.') : text('يمكن استلام كميات جديدة منها مرة أخرى.', 'New quantities can be received again.')}>
      {error && <Notice tone="error">{error}</Notice>}
      <DialogActions submitLabel={part.is_active ? text('أرشفة', 'Archive') : text('تنشيط', 'Make active')} busy={busy} onCancel={onClose} onSubmit={() => void save()} />
    </Dialog>
  )
}

export default function PartDetailsPage() {
  const { partId = '' } = useParams()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [params, setParams] = useSearchParams()
  const [dialog, setDialog] = useState<'edit' | 'archive' | 'stock' | null>(null)
  const allowed = Boolean(user && canReadMaintenance(user.role)), manages = Boolean(user && canManage(user.role)), admin = user?.role === 'admin'
  const part = useLoad(allowed ? partId : null, () => stockService.part(partId), ['inventory'])
  const stock = useLoad(allowed ? partId : null, () => stockService.all({ part_id: partId }), ['inventory', 'maintenance'])
  const hospitals = useLoad(manages ? 'hospitals' : null, referenceService.hospitals)
  if (!allowed) return <NoInventoryAccess />
  const dir = getLanguageDirection(language), error = part.error ?? stock.error
  if (error && !part.data) return <main dir={dir} className="p-1"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={() => { part.reload(); stock.reload() }}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice></main>
  if (!part.data || part.data.id !== partId) return <main dir={dir}><LoadingState label={text('جارٍ تحميل القطعة...', 'Loading the part...')} count={5} /></main>
  const p = part.data, rows = stock.data ?? []
  const row = rows.find((r) => r.hospital.id === params.get('hospital')) ?? rows.find((r) => r.hospital.id === user?.hospital_id) ?? rows[0]
  const without = (hospitals.data ?? []).filter((h) => h.is_active && (admin || h.id === user?.hospital_id) && !rows.some((r) => r.hospital.id === h.id))
  return (
    <main dir={dir} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('المخزون وقطع الغيار', 'Inventory & spare parts')} current={p.part_number} title={displayPart(p, language)}
        description={`${p.part_number} · ${categoryText(p.category, language)}${p.is_active ? '' : ` · ${text('مؤرشفة', 'Archived')}`}`}
        actions={<div className="flex flex-wrap gap-2"><Link to="/inventory" className={secondaryButton}><ChevronRight size={16} aria-hidden="true" className={language === 'ar' ? '' : 'rotate-180'} />{text('المخزون', 'Stock')}</Link>{manages && <>
          <button type="button" className={secondaryButton} onClick={() => setDialog('archive')}>{p.is_active ? <Archive size={16} aria-hidden="true" /> : <ArchiveRestore size={16} aria-hidden="true" />}{p.is_active ? text('أرشفة', 'Archive') : text('تنشيط', 'Make active')}</button>
          <button type="button" className={primaryButton} onClick={() => setDialog('edit')}><Pencil size={16} aria-hidden="true" />{text('تعديل البيانات', 'Edit details')}</button></>}</div>} />
      <InventoryNav />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <Card className="p-5"><PhotosPanel key={p.id} part={p} canManage={manages} />
          <dl className="mt-5 space-y-3 border-t border-slate-100 pt-4 text-sm">
            {([[text('الاسم بالإنجليزية', 'Arabic name'), language === 'ar' ? p.name_en : p.name], [text('الشركة المصنعة', 'Manufacturer'), p.manufacturer?.name], [text('الوحدة', 'Unit'), displayPartUnitLabel(p.unit, language)], [text('الأجهزة المتوافقة', 'Compatible devices'), p.device_models.map((m) => `${m.manufacturer.name} ${m.name}`).join('، ')], [text('الوصف', 'Description'), p.description]] as const).map(([label, value]) => <div key={label}><dt className="text-xs font-bold text-slate-500">{label}</dt><dd className="mt-0.5 whitespace-pre-wrap break-words font-semibold leading-6 text-slate-800"><bdi>{value || '—'}</bdi></dd></div>)}
          </dl>
        </Card>
        <div className="min-w-0 space-y-5">
          <Card title={text('المخزون', 'Stock')} icon={<Boxes size={18} aria-hidden="true" />} actions={<div className="flex flex-wrap items-center gap-2">
            {rows.length > 1 && <select aria-label={text('المستشفى', 'Hospital')} value={row?.hospital.id} onChange={(e) => setParams({ hospital: e.target.value }, { replace: true })} className={`${filterClass} w-auto! max-w-full`}>{rows.map((r) => <option key={r.id} value={r.hospital.id}>{displayHospitalName(r.hospital.name, language)} ({r.quantity_on_hand})</option>)}</select>}
            {rows.length === 1 && <span className="text-sm font-semibold text-slate-600">{displayHospitalName(rows[0].hospital.name, language)}</span>}
            {manages && p.is_active && rows.length > 0 && without.length > 0 && <button type="button" className={secondaryButton} onClick={() => setDialog('stock')}>{text('إضافة مستشفى', 'Add a hospital')}</button>}</div>}>
            {stock.loading && !stock.data ? <LoadingState label={text('جارٍ تحميل المخزون...', 'Loading stock...')} count={3} />
              : stock.error ? <div className="p-5"><Notice tone="error">{apiErrorText(stock.error, language)}</Notice></div>
              : row ? <StockPanel key={row.id} row={row} manages={manages} admin={admin} />
              : <EmptyState icon={<Boxes size={20} />} title={text('هذه القطعة غير مسجلة في مخزون مستشفاك', 'This part is not in your hospital’s stock')} action={manages && p.is_active && without.length > 0 && <button type="button" className={primaryButton} onClick={() => setDialog('stock')}>{text('إضافة إلى المخزون', 'Add to stock')}</button>} />}
          </Card>
        </div>
      </div>
      {row && <StockHistory key={row.id} row={row} />}
      {dialog === 'edit' && <PartFormDialog part={p} onClose={() => setDialog(null)} onSaved={() => setDialog(null)} />}
      {dialog === 'archive' && <ArchiveDialog part={p} onClose={() => setDialog(null)} />}
      {dialog === 'stock' && <StockPartDialog part={p} hospitals={without} onClose={() => setDialog(null)} onDone={() => setDialog(null)} />}
    </main>
  )
}
