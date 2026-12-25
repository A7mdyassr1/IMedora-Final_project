import { useState, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight } from 'lucide-react'

import { Dialog, DialogActions, Field, Notice } from '../../../components/ui/form'
import { inputClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { displayHospitalName, displayPart } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { companyService } from '../../../services/contract.service'
import { stockService } from '../../../services/inventory.service'
import { referenceService, type HospitalOption } from '../../../services/reference.service'
import type { PartDetails, StockRow } from '../../../types/inventory.types'
import { abovePrice, blendedAverage, multiply, parsePrice, parseQuantity } from '../../../utils/decimal'
import { formatDay, formatMoney, formatNumber, todayText } from '../../../utils/format'
import { supplierName } from '../labels'
import { Money } from './bits'
import { InventoryQuantity, Num } from './InventoryUnitDisplay'

type Change = readonly [label: string, before: ReactNode, after: ReactNode]

/** Fill in, look at what will change, then save. */
function ChangeDialog({ title, description, ready, changes, facts, warning, submitLabel, danger, save, onClose, onDone, children }: {
  title: string; description: string; ready: boolean; changes: Change[]; facts?: (readonly [string, ReactNode] | false)[]; warning?: ReactNode; submitLabel: string; danger?: boolean
  save: () => Promise<unknown>; onClose: () => void; onDone: (message: string) => void; children: ReactNode
}) {
  const { language, text } = useLanguage()
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const Arrow = language === 'ar' ? ArrowLeft : ArrowRight
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!confirming) { if (ready) { setError(''); setConfirming(true) } return }
    setBusy(true); setError('')
    try { await save(); onDone(text('تم الحفظ.', 'Saved.')) } catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Dialog title={title} description={description} busy={busy} onClose={onClose}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        {error && <Notice tone="error">{error}</Notice>}
        {!confirming ? children : <>
          <p className="text-sm font-semibold text-slate-700">{text('راجع التغيير قبل الحفظ:', 'Review the change before saving:')}</p>
          <dl className="divide-y divide-slate-100 rounded-lg border border-slate-200 text-sm">
            {changes.map(([label, before, after]) => <div key={label} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"><dt className="text-slate-500">{label}</dt><dd className="flex flex-wrap items-center gap-2 font-bold text-[#173b50]"><span className="font-normal text-slate-600">{before}</span><Arrow size={16} aria-label={text('تصبح', 'becomes')} className="text-slate-400" /><span>{after}</span></dd></div>)}
            {facts?.map((fact) => fact && <div key={fact[0]} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"><dt className="text-slate-500">{fact[0]}</dt><dd className="min-w-0 break-words font-semibold text-slate-800">{fact[1]}</dd></div>)}
          </dl>
        </>}
        {warning}
        {!confirming ? <DialogActions submitLabel={text('مراجعة', 'Review')} disabled={!ready} onCancel={onClose} />
          : <div className="flex flex-wrap justify-end gap-2 pt-4"><button type="button" className={secondaryButton} disabled={busy} onClick={() => { setConfirming(false); setError('') }}>{text('رجوع للتعديل', 'Back to edit')}</button><button type="submit" disabled={busy} className={danger ? primaryButton.replace('bg-[#117d64]', 'bg-rose-700').replace('hover:bg-[#0e7560]', 'hover:bg-rose-800') : primaryButton}>{busy ? text('جارٍ الحفظ...', 'Saving...') : submitLabel}</button></div>}
      </form>
    </Dialog>
  )
}

interface RowDialog { row: StockRow; onClose: () => void; onDone: (message: string) => void }

function useQuantity(row: { part: { unit: string } }) {
  const { text } = useLanguage()
  return {
    show: (quantity: number) => <InventoryQuantity quantity={quantity} unit={row.part.unit} />,
    error: (value: string, valid: boolean) => value && !valid ? text('أدخل عددًا صحيحًا مناسبًا.', 'Enter a suitable whole number.') : undefined,
  }
}
const priceError = (value: string, language: 'ar' | 'en') => value && !parsePrice(value) ? (language === 'ar' ? 'أدخل سعرًا أكبر من صفر، برقمين عشريين على الأكثر.' : 'Enter a price above zero with at most two decimals.') : undefined

export function ReceiveDialog({ row, onClose, onDone, onOpeningCost }: RowDialog & { onOpeningCost: () => void }) {
  const { language, text } = useLanguage()
  const [v, setV] = useState({ quantity: '', unit_price: '', supplier_id: '', received_on: todayText(), invoice_number: '', note: '' })
  const set = (change: Partial<typeof v>) => setV({ ...v, ...change })
  const suppliers = useLoad('suppliers', companyService.all)
  const { show, error } = useQuantity(row)
  const quantity = parseQuantity(v.quantity), price = parsePrice(v.unit_price)
  const above = price && abovePrice(price, row.target_price)
  const supplier = suppliers.data?.find((s) => s.id === v.supplier_id)
  if (row.quantity_on_hand > 0 && row.average_cost === null) return (
    <Dialog title={text('استلام كمية', 'Receive stock')} description={displayPart(row.part, language)} onClose={onClose}>
      <Notice tone="warning" action={<button type="button" className={secondaryButton} onClick={onOpeningCost}>{text('إدخال التكلفة الافتتاحية', 'Enter the opening cost')}</button>}>{text('الرصيد الحالي بدون سعر. أدخل تكلفته الافتتاحية مرة واحدة، ثم سجّل الاستلام ليُحسب المتوسط بشكل صحيح.', 'The stock on hand has no price. Enter its opening cost once, then record the receipt so the average is correct.')}</Notice>
    </Dialog>)
  return (
    <ChangeDialog title={text('استلام كمية', 'Receive stock')} description={`${displayPart(row.part, language)} · ${displayHospitalName(row.hospital.name, language)}`} onClose={onClose} onDone={onDone} submitLabel={text('تأكيد الاستلام', 'Confirm receipt')}
      ready={Boolean(quantity && price && supplier && v.received_on && v.received_on <= todayText())}
      save={() => stockService.receive(row.id, { ...v, quantity: quantity!, unit_price: price! })}
      changes={quantity && price ? [[text('الكمية', 'Quantity'), show(row.quantity_on_hand), show(row.quantity_on_hand + quantity)], [text('متوسط التكلفة', 'Average cost'), <Money key="b" value={row.average_cost} />, <Money key="a" value={blendedAverage(row.quantity_on_hand, row.average_cost, quantity, price)} />]] : []}
      facts={[[text('إجمالي الفاتورة لهذه القطعة', 'Purchase total'), quantity && price && <Money key="t" value={multiply(quantity, price)} />], [text('المورد', 'Supplier'), supplier && supplierName(supplier, language)], [text('تاريخ الاستلام', 'Received on'), formatDay(v.received_on, language)]]}
      warning={above && <Notice tone="warning">{text(`السعر أعلى من السعر المستهدف (${formatMoney(row.target_price, 'EGP', language)}) بمقدار ${formatMoney(above.difference, 'EGP', language)}، أي ${above.percent}%. يمكنك المتابعة.`, `The price is ${formatMoney(above.difference, 'EGP', language)} (${above.percent}%) above the target price of ${formatMoney(row.target_price, 'EGP', language)}. You can continue.`)}</Notice>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={text('الكمية المستلمة', 'Quantity received')} required error={error(v.quantity, quantity !== null)}><input required inputMode="numeric" dir="ltr" value={v.quantity} onChange={(e) => set({ quantity: e.target.value })} className={inputClass} /></Field>
        <Field label={text('سعر الوحدة (ج.م)', 'Unit price (EGP)')} required error={priceError(v.unit_price, language)}><input required inputMode="decimal" dir="ltr" value={v.unit_price} onChange={(e) => set({ unit_price: e.target.value })} className={inputClass} /></Field>
        <Field label={text('المورد', 'Supplier')} required hint={text('من قائمة شركات الصيانة.', 'From the list of maintenance companies.')}><select required value={v.supplier_id} onChange={(e) => set({ supplier_id: e.target.value })} className={inputClass}><option value="">{suppliers.loading ? text('جارٍ التحميل...', 'Loading...') : text('اختر المورد', 'Choose a supplier')}</option>{suppliers.data?.map((s) => <option key={s.id} value={s.id}>{supplierName(s, language)}</option>)}</select></Field>
        <Field label={text('تاريخ الاستلام', 'Received on')} required><input required type="date" max={todayText()} value={v.received_on} onChange={(e) => set({ received_on: e.target.value })} className={inputClass} /></Field>
        <Field label={text('رقم الفاتورة', 'Invoice number')}><input maxLength={100} dir="auto" value={v.invoice_number} onChange={(e) => set({ invoice_number: e.target.value })} className={inputClass} /></Field>
        <Field label={text('ملاحظة', 'Note')}><input maxLength={500} dir="auto" value={v.note} onChange={(e) => set({ note: e.target.value })} className={inputClass} /></Field>
      </div>
      {Boolean(suppliers.error) && <Notice tone="error" action={<button type="button" className={secondaryButton} onClick={suppliers.reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(suppliers.error, language)}</Notice>}
    </ChangeDialog>
  )
}

export function OpeningCostDialog({ row, onClose, onDone }: RowDialog) {
  const { language, text } = useLanguage()
  const [cost, setCost] = useState(''), [reason, setReason] = useState('')
  const price = parsePrice(cost)
  return (
    <ChangeDialog title={text('التكلفة الافتتاحية', 'Opening cost')} description={text('تُدخل مرة واحدة للرصيد الموجود بدون سعر، وتُحفظ في سجل التدقيق.', 'Entered once for stock that has no price, and kept in the audit log.')} onClose={onClose} onDone={onDone} submitLabel={text('حفظ التكلفة', 'Save cost')}
      ready={Boolean(price && reason.trim())} save={() => stockService.openingCost(row.id, price!, reason)}
      changes={price ? [[text('تكلفة الوحدة', 'Unit cost'), <Money key="b" value={null} />, <Money key="a" value={price} />], [text('قيمة الرصيد', 'Stock value'), <Money key="vb" value={null} />, <Money key="va" value={multiply(row.quantity_on_hand, price)} />]] : []} facts={[[text('السبب', 'Reason'), reason]]}>
      <Field label={text('تكلفة الوحدة (ج.م)', 'Unit cost (EGP)')} required error={priceError(cost, language)}><input required inputMode="decimal" dir="ltr" value={cost} onChange={(e) => setCost(e.target.value)} className={inputClass} /></Field>
      <Field label={text('مصدر السعر أو السبب', 'Source of the price or reason')} required><input required maxLength={500} dir="auto" value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} /></Field>
    </ChangeDialog>
  )
}

export function CorrectDialog({ row, loss = false, onClose, onDone }: RowDialog & { loss?: boolean }) {
  const { language, text } = useLanguage()
  const [quantity, setQuantity] = useState(''), [reason, setReason] = useState('')
  const { show, error } = useQuantity(row)
  const typed = parseQuantity(quantity, loss ? 1 : 0)
  const after = typed === null ? null : loss ? row.quantity_on_hand - typed : typed
  const valid = after !== null && after >= 0 && after !== row.quantity_on_hand
  const change = after === null ? 0 : after - row.quantity_on_hand
  return (
    <ChangeDialog danger={loss} title={loss ? text('تسجيل تالف أو مفقود', 'Record damage or loss') : text('تصحيح الكمية', 'Correct the quantity')} description={`${displayPart(row.part, language)} · ${text('المسجل الآن', 'Recorded now')}: ${formatNumber(row.quantity_on_hand, language)}`} onClose={onClose} onDone={onDone} submitLabel={loss ? text('تسجيل التالف', 'Record loss') : text('حفظ التصحيح', 'Save correction')}
      ready={valid && Boolean(reason.trim())} save={() => stockService.adjust(row.id, loss ? 'loss' : 'correction', change, reason)}
      changes={after !== null ? [[text('الكمية', 'Quantity'), show(row.quantity_on_hand), show(after)]] : []}
      facts={[[text('الفرق', 'Difference'), <Num key="d" signed value={change} />], Boolean(row.average_cost) && [text('قيمة الفرق', 'Value of the difference'), <Money key="v" value={row.average_cost && multiply(change, row.average_cost)} />], [text('السبب', 'Reason'), reason]]}>
      <Field label={loss ? text('الكمية التالفة أو المفقودة', 'Damaged or lost quantity') : text('الكمية الفعلية الآن', 'Actual quantity now')} required error={error(quantity, typed !== null && after! >= 0) ?? (typed !== null && after === row.quantity_on_hand ? text('هذه هي الكمية المسجلة بالفعل.', 'This is the recorded quantity already.') : undefined)}><input required inputMode="numeric" dir="ltr" value={quantity} onChange={(e) => setQuantity(e.target.value)} className={inputClass} /></Field>
      <Field label={text('السبب', 'Reason')} required><input required maxLength={500} dir="auto" value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} /></Field>
    </ChangeDialog>
  )
}

export function TransferDialog({ row, onClose, onDone }: RowDialog) {
  const { language, text } = useLanguage()
  const [to, setTo] = useState(''), [quantity, setQuantity] = useState(''), [reason, setReason] = useState('')
  const hospitals = useLoad('hospitals', referenceService.hospitals)
  const there = useLoad(to || null, () => stockService.list({ hospital_id: to, part_id: row.part.id, page: 1, page_size: 1 }))
  const { show, error } = useQuantity(row)
  const typed = parseQuantity(quantity), valid = typed !== null && typed <= row.quantity_on_hand
  const target = hospitals.data?.find((h) => h.id === to), targetNow = there.data?.items[0]?.quantity_on_hand ?? 0
  return (
    <ChangeDialog title={text('تحويل إلى مستشفى آخر', 'Transfer to another hospital')} description={`${displayPart(row.part, language)} · ${displayHospitalName(row.hospital.name, language)}`} onClose={onClose} onDone={onDone} submitLabel={text('تأكيد التحويل', 'Confirm transfer')}
      ready={Boolean(valid && target && there.data && reason.trim())} save={() => stockService.transfer(row.id, to, typed!, reason)}
      changes={valid && target ? [[displayHospitalName(row.hospital.name, language), show(row.quantity_on_hand), show(row.quantity_on_hand - typed)], [displayHospitalName(target.name, language), show(targetNow), show(targetNow + typed)]] : []} facts={[[text('السبب', 'Reason'), reason]]}>
      <Field label={text('المستشفى المستلم', 'Receiving hospital')} required><select required value={to} onChange={(e) => setTo(e.target.value)} className={inputClass}><option value="">{text('اختر المستشفى', 'Choose a hospital')}</option>{hospitals.data?.filter((h) => h.is_active && h.id !== row.hospital.id).map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select></Field>
      <Field label={text('الكمية', 'Quantity')} required hint={text(`المتاح ${formatNumber(row.quantity_on_hand, language)}`, `${row.quantity_on_hand} on hand`)} error={error(quantity, valid)}><input required inputMode="numeric" dir="ltr" value={quantity} onChange={(e) => setQuantity(e.target.value)} className={inputClass} /></Field>
      <Field label={text('السبب', 'Reason')} required><input required maxLength={500} dir="auto" value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} /></Field>
      {Boolean(hospitals.error ?? there.error) && <Notice tone="error">{apiErrorText(hospitals.error ?? there.error, language)}</Notice>}
    </ChangeDialog>
  )
}

const settingsOf = (row?: StockRow) => ({ minimum: row?.reorder_threshold?.toString() ?? '', target: row?.target_quantity?.toString() ?? '', price: row?.target_price ?? '', store: row?.store ?? '', shelf: row?.shelf ?? '', bin: row?.bin ?? '' })
type SettingsValue = ReturnType<typeof settingsOf>

function readSettings(v: SettingsValue) {
  const minimum = v.minimum ? parseQuantity(v.minimum, 0) : null, target = v.target ? parseQuantity(v.target) : null, price = v.price ? parsePrice(v.price) : null
  const below = minimum !== null && target !== null && target < minimum
  return {
    valid: !(v.minimum && minimum === null) && !(v.target && target === null) && !(v.price && !price) && !below, below, minimum, target, price,
    body: { reorder_threshold: minimum, target_quantity: target, target_price: price, store: v.store.trim() || null, shelf: v.shelf.trim() || null, bin: v.bin.trim() || null },
  }
}

function SettingsFields({ value, onChange }: { value: SettingsValue; onChange: (value: SettingsValue) => void }) {
  const { language, text } = useLanguage()
  const { below, minimum, target } = readSettings(value)
  const set = (change: Partial<SettingsValue>) => onChange({ ...value, ...change })
  const number = text('أدخل عددًا صحيحًا مناسبًا.', 'Enter a suitable whole number.')
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <Field label={text('الحد الأدنى', 'Minimum')} error={value.minimum && minimum === null ? number : undefined}><input inputMode="numeric" dir="ltr" value={value.minimum} onChange={(e) => set({ minimum: e.target.value })} className={inputClass} /></Field>
      <Field label={text('الكمية المستهدفة', 'Target quantity')} error={value.target && target === null ? number : below ? text('أقل من الحد الأدنى.', 'Below the minimum.') : undefined}><input inputMode="numeric" dir="ltr" value={value.target} onChange={(e) => set({ target: e.target.value })} className={inputClass} /></Field>
      <Field label={text('السعر المستهدف (ج.م)', 'Target price (EGP)')} error={priceError(value.price, language)}><input inputMode="decimal" dir="ltr" value={value.price} onChange={(e) => set({ price: e.target.value })} className={inputClass} /></Field>
      <Field label={text('المخزن', 'Store')}><input maxLength={100} dir="auto" value={value.store} onChange={(e) => set({ store: e.target.value })} className={inputClass} /></Field>
      <Field label={text('الرف', 'Shelf')}><input maxLength={50} dir="auto" value={value.shelf} onChange={(e) => set({ shelf: e.target.value })} className={inputClass} /></Field>
      <Field label={text('الصندوق', 'Bin')}><input maxLength={50} dir="auto" value={value.bin} onChange={(e) => set({ bin: e.target.value })} className={inputClass} /></Field>
    </div>
  )
}

export function SettingsDialog({ row, onClose, onDone }: RowDialog) {
  const { language, text } = useLanguage()
  const [v, setV] = useState(settingsOf(row))
  const read = readSettings(v), before = settingsOf(row), none = text('غير محدد', 'Not set')
  const labels: Record<keyof SettingsValue, string> = { minimum: text('الحد الأدنى', 'Minimum'), target: text('الكمية المستهدفة', 'Target quantity'), price: text('السعر المستهدف', 'Target price'), store: text('المخزن', 'Store'), shelf: text('الرف', 'Shelf'), bin: text('الصندوق', 'Bin') }
  const changed = (Object.keys(labels) as (keyof SettingsValue)[]).filter((key) => v[key].trim() !== before[key])
  return (
    <ChangeDialog title={text('الحدود ومكان التخزين', 'Limits and storage place')} description={`${displayPart(row.part, language)} · ${displayHospitalName(row.hospital.name, language)}`} onClose={onClose} onDone={onDone} submitLabel={text('حفظ', 'Save')}
      ready={read.valid && changed.length > 0} save={() => stockService.settings(row.id, read.body)} changes={changed.map((key) => [labels[key], before[key] || none, v[key].trim() || none])}>
      <SettingsFields value={v} onChange={setV} />
    </ChangeDialog>
  )
}

/** Starts the stock of a part at a hospital that does not keep it yet. */
export function StockPartDialog({ part, hospitals, onClose, onDone }: { part: PartDetails; hospitals: Pick<HospitalOption, 'id' | 'name'>[]; onClose: () => void; onDone: (message: string) => void }) {
  const { language, text } = useLanguage()
  const [hospital, setHospital] = useState(hospitals.length === 1 ? hospitals[0].id : '')
  const [opening, setOpening] = useState('0'), [cost, setCost] = useState(''), [reason, setReason] = useState('')
  const [settings, setSettings] = useState(settingsOf())
  const read = readSettings(settings), quantity = parseQuantity(opening, 0), price = cost ? parsePrice(cost) : null
  const { show, error } = useQuantity({ part })
  const chosen = hospitals.find((h) => h.id === hospital)
  return (
    <ChangeDialog title={text('إضافة إلى مخزون مستشفى', 'Add to a hospital’s stock')} description={displayPart(part, language)} onClose={onClose} onDone={onDone} submitLabel={text('إضافة إلى المخزون', 'Add to stock')}
      ready={Boolean(chosen && quantity !== null && read.valid && (!cost || (price && quantity)) && (!quantity || reason.trim()))}
      save={() => stockService.create({ ...read.body, part_id: part.id, hospital_id: hospital, quantity_on_hand: quantity!, unit_cost: quantity ? price : null, reason: reason.trim() || null })}
      changes={[[text('الكمية', 'Quantity'), text('غير مسجلة', 'Not stocked'), show(quantity ?? 0)]]} facts={[[text('المستشفى', 'Hospital'), chosen && displayHospitalName(chosen.name, language)], Boolean(quantity) && [text('تكلفة الوحدة', 'Unit cost'), <Money key="c" value={price} />]]}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={text('المستشفى', 'Hospital')} required><select required value={hospital} disabled={hospitals.length === 1} onChange={(e) => setHospital(e.target.value)} className={inputClass}><option value="">{text('اختر المستشفى', 'Choose a hospital')}</option>{hospitals.map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select></Field>
        <Field label={text('الرصيد الافتتاحي', 'Opening quantity')} required error={error(opening, quantity !== null)}><input required inputMode="numeric" dir="ltr" value={opening} onChange={(e) => setOpening(e.target.value)} className={inputClass} /></Field>
        {Boolean(quantity) && <>
          <Field label={text('تكلفة الوحدة (ج.م)', 'Unit cost (EGP)')} hint={text('اتركها فارغة إذا كان السعر غير معروف.', 'Leave empty when the price is not known.')} error={priceError(cost, language)}><input inputMode="decimal" dir="ltr" value={cost} onChange={(e) => setCost(e.target.value)} className={inputClass} /></Field>
          <Field label={text('مصدر الرصيد', 'Where the stock comes from')} required><input required maxLength={500} dir="auto" value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} /></Field>
        </>}
      </div>
      <SettingsFields value={settings} onChange={setSettings} />
    </ChangeDialog>
  )
}
