import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ChevronRight, CircleCheck, CircleX, Pencil, Search } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable from '../../../components/ui/DataTable'
import ReportButton from '../../../components/ui/ReportButton'
import SummaryCard from '../../../components/ui/SummaryCard'
import { Card, Dialog, EmptyState, Field, Notice } from '../../../components/ui/form'
import { filterClass, inputClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import LoadingState from '../../../components/ui/loading-state'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayHospitalName, displayPart } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import type { CountLine, StockCount } from '../../../types/inventory.types'
import { parseQuantity } from '../../../utils/decimal'
import { formatMoment, formatMoney, formatNumber } from '../../../utils/format'
import { canCorrectMaintenanceRecord as canManage } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { InventoryNav, Money, NoInventoryAccess, PartLabel } from '../components/bits'
import { Num } from '../components/InventoryUnitDisplay'
import { countColors, countText, place } from '../labels'

/** Counted quantities of one hospital. An empty box means "not counted": that part stays as it is. */
function CountEditor({ hospitalId, count, onSaved }: { hospitalId: string; count?: StockCount; onSaved: (count: StockCount) => void }) {
  const { language, text } = useLanguage()
  const stock = useLoad(hospitalId || null, () => stockService.all({ hospital_id: hospitalId }))
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries((count?.lines ?? []).filter((l) => !l.changed_since).map((l) => [l.inventory_id, String(l.counted_quantity)])))
  const [note, setNote] = useState(count?.note ?? '')
  const [search, setSearch] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (stock.error) return <Notice tone="error" action={<button type="button" className={secondaryButton} onClick={stock.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(stock.error, language)}</Notice>
  if (!stock.data) return <LoadingState label={text('جارٍ تحميل القطع...', 'Loading parts...')} count={5} />
  const term = search.trim().toLowerCase()
  const shown = stock.data.filter((r) => !term || `${r.part.name} ${r.part.name_en ?? ''} ${r.part.part_number} ${place(r)}`.toLowerCase().includes(term))
  const typed = Object.entries(values).filter(([, value]) => value.trim())
  const wrong = typed.filter(([, value]) => parseQuantity(value, 0) === null).length
  async function save() {
    setBusy(true); setError('')
    const lines = typed.map(([inventory_id, value]) => ({ inventory_id, counted_quantity: parseQuantity(value, 0)! }))
    try { onSaved(await (count ? stockService.saveCount(count.id, note, lines) : stockService.startCount(hospitalId, note, lines))) } catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Card>
      <div className="grid gap-4 border-b border-slate-100 p-4 sm:grid-cols-2">
        <Field label={text('ملاحظة', 'Note')}><input maxLength={500} dir="auto" value={note} disabled={busy} onChange={(e) => setNote(e.target.value)} className={inputClass} /></Field>
        <Field label={text('بحث', 'Search')}><span className="relative mt-1.5 block"><Search size={16} aria-hidden="true" className="absolute start-3 top-3.5 text-slate-400" /><input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={text('الاسم أو الرقم أو المكان', 'Name, number or place')} className={`${filterClass} min-h-11 ps-9 font-normal`} /></span></Field>
      </div>
      {!stock.data.length ? <EmptyState title={text('لا توجد قطع في مخزون هذا المستشفى', 'This hospital has no parts in stock')} />
        : !shown.length ? <EmptyState title={text('لا توجد قطع مطابقة', 'No matching parts')} />
        : <ul className="divide-y divide-slate-100">{shown.map((r) => {
          const value = values[r.id] ?? '', number = parseQuantity(value, 0), bad = Boolean(value.trim()) && number === null
          return <li key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <span className="min-w-0 flex-1 basis-52"><PartLabel part={r.part} extra={place(r) && <> · <bdi>{place(r)}</bdi></>} /></span>
            <span className="text-xs text-slate-500">{text('المسجل', 'Recorded')}: <strong className="text-sm text-slate-800"><Num value={r.quantity_on_hand} /></strong></span>
            <label className="flex items-center gap-2 text-xs font-semibold text-slate-600">{text('المعدود', 'Counted')}<input inputMode="numeric" dir="ltr" value={value} disabled={busy} aria-invalid={bad} aria-label={`${text('الكمية المعدودة', 'Counted quantity')}: ${displayPart(r.part, language)}`} onChange={(e) => setValues({ ...values, [r.id]: e.target.value })} className={`${filterClass} w-24! text-center font-bold ${bad ? 'border-rose-700' : ''}`} /></label>
            <span className="ms-auto w-12 text-end text-sm font-bold tabular-nums"><bdi dir="ltr" className={number !== null && number !== r.quantity_on_hand ? 'text-amber-800' : 'text-slate-500'}><Num signed value={number === null ? null : number - r.quantity_on_hand} /></bdi></span>
          </li>
        })}</ul>}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 p-4">
        <p className="text-sm text-slate-600">{text(`عُدّ ${formatNumber(typed.length, language)} من ${formatNumber(stock.data.length, language)} صنف. اترك ما لم تعدّه فارغًا.`, `${typed.length} of ${stock.data.length} parts counted. Leave the rest empty.`)}</p>
        <button type="button" className={primaryButton} disabled={busy || !typed.length || wrong > 0} onClick={() => void save()}>{busy ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ ومراجعة الفروق', 'Save and review differences')}</button>
      </div>
      {(error || wrong > 0) && <div className="px-4 pb-4"><Notice tone="error">{error || text('بعض الكميات غير صحيحة.', 'Some quantities are not valid.')}</Notice></div>}
    </Card>
  )
}

function CountReview({ count, onEdit }: { count: StockCount; onEdit: () => void }) {
  const { language, text } = useLanguage()
  const [ask, setAsk] = useState<'approve' | 'cancel' | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const money = (value: string) => formatMoney(value, count.currency, language)
  const lines = [...(count.lines ?? [])].sort((a, b) => Number(b.difference !== 0) - Number(a.difference !== 0))
  const stale = count.status === 'draft' && lines.some((l) => l.changed_since)
  async function run() {
    setBusy(true); setError('')
    try { await (ask === 'approve' ? stockService.approveCount(count.id) : stockService.cancelCount(count.id)); setAsk(null) } catch (reason) { setError(apiErrorText(reason, language)) } finally { setBusy(false) }
  }
  return (
    <>
      <section aria-label={text('ملخص الجرد', 'Count summary')} className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <SummaryCard label={text('أصناف معدودة', 'Parts counted')} value={formatNumber(count.lines_total, language)} hint={text(`${formatNumber(count.lines_different, language)} بها فرق`, `${count.lines_different} different`)} icon={CircleCheck} tone="slate" />
        <SummaryCard small label={text('زيادة', 'Surplus')} value={money(count.surplus_value)} icon={CircleCheck} tone="teal" />
        <SummaryCard small label={text('عجز', 'Shortage')} value={money(count.shortage_value)} icon={CircleX} tone="rose" />
        <SummaryCard small label={text('صافي الفرق', 'Net difference')} value={money(count.net_value)} hint={count.unpriced_differences ? text(`${formatNumber(count.unpriced_differences, language)} بدون سعر وغير داخلة`, `${count.unpriced_differences} without a price, not included`) : undefined} icon={CircleCheck} tone="amber" />
      </section>
      {stale && <Notice tone="warning">{text('تغيّر رصيد بعض القطع بعد عدّها. أعد عدّ القطع المميزة قبل الاعتماد.', 'The stock of some parts changed after they were counted. Count the marked parts again before approving.')}</Notice>}
      <Card title={text('الفروق', 'Differences')} actions={<div className="flex flex-wrap gap-2">
        <ReportButton type="stock_count" title={text('نتيجة الجرد', 'Stock count result')} excel filters={{ stock_count_id: count.id }} />
        {count.status === 'draft' && <><button type="button" className={secondaryButton} onClick={() => { setError(''); setAsk('cancel') }}>{text('إلغاء الجرد', 'Cancel count')}</button><button type="button" className={secondaryButton} onClick={onEdit}><Pencil size={16} aria-hidden="true" />{text('تعديل الكميات', 'Edit quantities')}</button><button type="button" className={primaryButton} disabled={stale} onClick={() => { setError(''); setAsk('approve') }}>{text('اعتماد الجرد', 'Approve count')}</button></>}</div>}>
        <DataTable<CountLine> label={text('الفروق', 'Differences')} rows={lines} rowKey={(l) => l.inventory_id} columns={[
          { key: 'part', label: text('القطعة', 'Part'), heading: true, render: (l) => <PartLabel part={l.part} extra={l.changed_since && <span className="font-bold text-amber-800"> · {text('تغيّر الرصيد', 'Stock changed')}</span>} /> },
          { key: 'place', label: text('المكان', 'Place'), render: (l) => <bdi>{place(l) || '—'}</bdi> },
          { key: 'system', label: text('المسجل', 'Recorded'), end: true, render: (l) => <Num value={l.system_quantity} /> },
          { key: 'counted', label: text('المعدود', 'Counted'), end: true, render: (l) => <Num value={l.counted_quantity} /> },
          { key: 'difference', label: text('الفرق', 'Difference'), end: true, render: (l) => <bdi dir="ltr" className={`font-bold ${l.difference < 0 ? 'text-rose-700' : l.difference > 0 ? 'text-emerald-800' : 'text-slate-500'}`}><Num signed value={l.difference} /></bdi> },
          { key: 'cost', label: text('تكلفة الوحدة', 'Unit cost'), end: true, render: (l) => <Money value={l.unit_cost} /> },
          { key: 'value', label: text('قيمة الفرق', 'Value'), end: true, render: (l) => l.difference === 0 ? '—' : <Money value={l.difference_value} /> },
        ]} />
      </Card>
      {ask && <Dialog busy={busy} onClose={() => setAsk(null)} title={ask === 'approve' ? text('اعتماد الجرد؟', 'Approve the count?') : text('إلغاء الجرد؟', 'Cancel the count?')}
        description={ask === 'approve' ? text(`سيُصحَّح رصيد ${formatNumber(count.lines_different, language)} صنف بصافي قيمة ${money(count.net_value)}. لا يمكن التراجع عن الاعتماد.`, `The stock of ${count.lines_different} parts will be corrected, with a net value of ${money(count.net_value)}. This cannot be undone.`) : text('لن يتغير الرصيد، ويبقى الجرد في السجل كملغى.', 'The stock does not change. The count stays in the list as cancelled.')}>
        {error && <Notice tone="error">{error}</Notice>}
        <div className="flex flex-wrap justify-end gap-2 pt-4"><button type="button" className={secondaryButton} disabled={busy} onClick={() => setAsk(null)}>{text('رجوع', 'Back')}</button><button type="button" className={primaryButton} disabled={busy} onClick={() => void run()}>{busy ? text('جارٍ التنفيذ...', 'Working...') : ask === 'approve' ? text('اعتماد', 'Approve') : text('إلغاء الجرد', 'Cancel count')}</button></div>
      </Dialog>}
    </>
  )
}

export default function StockCountPage() {
  const { countId } = useParams()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const allowed = Boolean(user && canManage(user.role)), admin = user?.role === 'admin'
  const [chosen, setChosen] = useState(''), [editing, setEditing] = useState(false)
  const count = useLoad(allowed && countId ? countId : null, () => stockService.count(countId!), ['inventory'])
  const hospitals = useLoad(allowed && !countId ? 'hospitals' : null, referenceService.hospitals)
  if (!allowed) return <NoInventoryAccess managersOnly />
  const c = count.data, hospital = chosen || user?.hospital_id || ''
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('جرد المخزون', 'Stock counts')} current={countId ? text('نتيجة الجرد', 'Count') : text('جرد جديد', 'New count')} title={countId ? text('نتيجة الجرد', 'Stock count') : text('جرد جديد', 'New count')}
        description={c ? `${displayHospitalName(c.hospital.name, language)} · ${formatMoment(c.created_at, language)}` : text('أدخل الكمية الفعلية لكل قطعة تعدّها.', 'Enter the actual quantity of every part you count.')}
        actions={<div className="flex flex-wrap items-center gap-2">{c && <span className={`inline-flex rounded-full px-3 py-1.5 text-sm font-bold ${countColors[c.status]}`}>{countText(c.status, language)}</span>}<Link to="/inventory/counts" className={secondaryButton}><ChevronRight size={16} aria-hidden="true" className={language === 'ar' ? '' : 'rotate-180'} />{text('كل الجرد', 'All counts')}</Link></div>} />
      <InventoryNav />
      {!countId ? <>
        {admin && <Field label={text('المستشفى', 'Hospital')} className="max-w-md"><select value={hospital} onChange={(e) => setChosen(e.target.value)} className={inputClass}>{!hospital && <option value="">{text('اختر المستشفى', 'Choose a hospital')}</option>}{hospitals.data?.filter((h) => h.is_active).map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select></Field>}
        {hospital && <CountEditor key={hospital} hospitalId={hospital} onSaved={(saved) => navigate(`/inventory/counts/${saved.id}`, { replace: true })} />}
      </> : count.error ? <Notice tone="error" action={<button type="button" className={secondaryButton} onClick={count.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(count.error, language)}</Notice>
        : !c ? <LoadingState label={text('جارٍ تحميل الجرد...', 'Loading the count...')} count={5} />
        : editing && c.status === 'draft' ? <CountEditor hospitalId={c.hospital.id} count={c} onSaved={() => setEditing(false)} />
        : <>
          {(c.note || c.approved_by) && <p className="text-sm text-slate-600"><span dir="auto">{c.note}</span>{c.approved_by && <span className="block">{text('اعتمده', 'Approved by')} {displayDemoPersonName(c.approved_by.name, language)} · {formatMoment(c.approved_at, language)}</span>}</p>}
          <CountReview count={c} onEdit={() => setEditing(true)} />
        </>}
    </main>
  )
}
