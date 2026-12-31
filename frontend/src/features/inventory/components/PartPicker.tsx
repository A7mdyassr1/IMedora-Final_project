import { useState } from 'react'

import { filterClass } from '../../../components/ui/form-styles'
import { displayPart } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import type { MaintenancePartStock } from '../../../types/maintenance.types'
import { PartPhoto } from './bits'
import { InventoryQuantity } from './InventoryUnitDisplay'

/** Chooses a part from the hospital's stock by picture, name or number. A part that ran out cannot be chosen. */
export default function PartPicker({ stock, value, onChange, disabled }: { stock: MaintenancePartStock[]; value: string; onChange: (partId: string) => void; disabled?: boolean }) {
  const { language, text } = useLanguage()
  const [search, setSearch] = useState('')
  const term = search.trim().toLowerCase()
  const shown = stock.filter(({ part }) => part.id === value || !term || `${part.name} ${part.name_en ?? ''} ${displayPart(part, language)} ${part.part_number}`.toLowerCase().includes(term))
  return (
    <fieldset disabled={disabled} className="min-w-0">
      <legend className="mb-1 text-xs font-semibold text-slate-600">{text('إضافة قطعة من مخزون المستشفى', 'Add a part from the hospital’s stock')}</legend>
      <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault() }} placeholder={text('ابحث باسم القطعة أو رقمها', 'Search by part name or number')} aria-label={text('بحث في القطع', 'Search parts')} className={filterClass} />
      <div className="mt-2 max-h-64 overflow-y-auto rounded-lg border border-slate-200 bg-white">
        {shown.map(({ part, quantity_on_hand }) => (
          <label key={part.id} className={`flex min-h-14 items-center gap-3 border-b border-slate-100 px-3 py-2 last:border-b-0 ${quantity_on_hand ? 'cursor-pointer hover:bg-slate-50' : 'opacity-60'} ${value === part.id ? 'bg-teal-50' : ''}`}>
            <input type="radio" name="stock-part" value={part.id} checked={value === part.id} disabled={!quantity_on_hand} onChange={() => onChange(part.id)} className="h-4 w-4 shrink-0 accent-teal-700" />
            <PartPhoto part={part} />
            <span className="min-w-0 flex-1 text-sm"><span className="block break-words font-semibold text-slate-800">{displayPart(part, language)}</span><bdi dir="ltr" className="text-xs text-slate-500">{part.part_number}</bdi></span>
            <span className="shrink-0 text-xs font-semibold text-slate-600">{quantity_on_hand ? <InventoryQuantity quantity={quantity_on_hand} unit={part.unit} /> : text('نفد المخزون', 'Out of stock')}</span>
          </label>
        ))}
        {!shown.length && <p className="p-4 text-center text-sm text-slate-500">{text('لا توجد قطع مطابقة.', 'No matching parts.')}</p>}
      </div>
    </fieldset>
  )
}
