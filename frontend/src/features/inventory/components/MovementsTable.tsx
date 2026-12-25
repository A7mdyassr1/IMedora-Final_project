import DataTable, { type Column } from '../../../components/ui/DataTable'
import { displayDemoPersonName, displayHospitalName } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import type { Movement } from '../../../types/inventory.types'
import { formatDay, formatMoment } from '../../../utils/format'
import { movementText, supplierName } from '../labels'
import { Money, PartLabel } from './bits'
import { Num } from './InventoryUnitDisplay'

/** Rows of the stock ledger. */
export default function MovementsTable({ movements, showPart = false, showHospital = false }: { movements: Movement[]; showPart?: boolean; showHospital?: boolean }) {
  const { language, text } = useLanguage()
  const prices = !movements[0]?.prices_hidden
  function details(m: Movement) {
    const lines = [
      m.supplier && `${text('المورد', 'Supplier')}: ${supplierName(m.supplier, language)}`, m.invoice_number && `${text('فاتورة', 'Invoice')}: ${m.invoice_number}`,
      m.received_on && `${text('استُلمت', 'Received')}: ${formatDay(m.received_on, language)}`,
      m.other_hospital && `${m.kind === 'transfer_out' ? text('إلى', 'To') : text('من', 'From')}: ${displayHospitalName(m.other_hospital.name, language)}`, m.reason,
    ].filter(Boolean)
    return lines.length ? <span className="mt-0.5 block max-w-xs space-y-0.5 text-xs leading-5 text-slate-600">{lines.map((line) => <span key={line as string} dir="auto" className="block break-words">{line}</span>)}</span> : null
  }
  const columns: (Column<Movement> | false)[] = [
    showPart && { key: 'part', label: text('القطعة', 'Part'), heading: true, render: (m) => <span className="block min-w-44"><PartLabel part={m.part} /></span> },
    { key: 'kind', label: text('الحركة', 'Movement'), render: (m) => <span className="block min-w-40"><span className="font-semibold text-slate-800">{movementText(m.kind, language)}</span>{details(m)}</span> },
    { key: 'at', label: text('الوقت والمستخدم', 'Time and user'), render: (m) => <span className="inline-block min-w-28 text-xs text-slate-600"><time dateTime={m.at} className="block">{formatMoment(m.at, language)}</time>{m.by && <span className="block font-semibold">{displayDemoPersonName(m.by.name, language)}</span>}</span> },
    showHospital && { key: 'hospital', label: text('المستشفى', 'Hospital'), render: (m) => displayHospitalName(m.hospital.name, language) },
    { key: 'change', label: text('التغيير', 'Change'), end: true, render: (m) => <strong><Num signed value={m.quantity_change} /></strong> },
    { key: 'after', label: text('قبل ← بعد', 'Before → after'), end: true, render: (m) => <span className="whitespace-nowrap tabular-nums"><Num value={m.quantity_before} /> {language === 'ar' ? '←' : '→'} <Num value={m.quantity_after} /></span> },
    prices && { key: 'cost', label: text('تكلفة الوحدة', 'Unit cost'), end: true, render: (m) => <Money value={m.unit_cost} /> },
    prices && { key: 'value', label: text('القيمة', 'Value'), end: true, render: (m) => m.quantity_change === 0 ? '—' : <Money value={m.value} /> },
  ]
  return <DataTable label={text('حركات المخزون', 'Stock movements')} columns={columns.filter((c) => c !== false)} rows={movements} rowKey={(m) => m.id} />
}
