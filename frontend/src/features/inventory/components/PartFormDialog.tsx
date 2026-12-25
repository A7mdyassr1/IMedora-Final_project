import { useState, type FormEvent } from 'react'

import { Dialog, DialogActions, Field, Notice } from '../../../components/ui/form'
import { filterClass, inputClass } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { displayPartUnitLabel } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import { referenceService } from '../../../services/reference.service'
import type { PartCategory, PartDetails } from '../../../types/inventory.types'
import { CATEGORIES, UNITS, categoryText } from '../labels'

/** Adds or edits a part of the catalog, which all hospitals share. */
export default function PartFormDialog({ part, onClose, onSaved }: { part?: PartDetails; onClose: () => void; onSaved: (part: PartDetails) => void }) {
  const { language, text } = useLanguage()
  const [v, setV] = useState({ name: part?.name ?? '', name_en: part?.name_en ?? '', part_number: part?.part_number ?? '', unit: part?.unit ?? 'piece', category: part?.category ?? 'other' as PartCategory, manufacturer_id: part?.manufacturer?.id ?? '', description: part?.description ?? '' })
  const [models, setModels] = useState<string[]>(part?.device_models.map((m) => m.id) ?? [])
  const [search, setSearch] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lists = useLoad('lists', async () => ({ manufacturers: await referenceService.manufacturers(), models: await referenceService.deviceModels() }))
  const set = (change: Partial<typeof v>) => setV({ ...v, ...change })
  const units: string[] = (UNITS as readonly string[]).includes(v.unit) ? [...UNITS] : [...UNITS, v.unit]
  const term = search.trim().toLowerCase()
  const shown = lists.data?.models.filter((m) => !term || `${m.manufacturer_name} ${m.name}`.toLowerCase().includes(term)) ?? []
  const wrongNumber = /\s/.test(v.part_number.trim())
  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true); setError('')
    const input = { ...v, name_en: v.name_en.trim() || null, manufacturer_id: v.manufacturer_id || null, description: v.description.trim() || null, device_model_ids: models }
    try { onSaved(await (part ? stockService.updatePart(part.id, input) : stockService.createPart(input))) } catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Dialog wide busy={busy} onClose={onClose} title={part ? text('تعديل بيانات القطعة', 'Edit part') : text('قطعة جديدة', 'New part')} description={text('بيانات القطعة مشتركة بين المستشفيات. الكميات والأسعار خاصة بكل مستشفى.', 'Part details are shared by all hospitals. Quantities and prices belong to each hospital.')}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        {error && <Notice tone="error">{error}</Notice>}
        {Boolean(lists.error) && <Notice tone="error">{apiErrorText(lists.error, language)}</Notice>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={text('اسم القطعة بالعربية', 'Part name in Arabic')} required><input required maxLength={255} dir="rtl" value={v.name} onChange={(e) => set({ name: e.target.value })} className={inputClass} /></Field>
          <Field label={text('اسم القطعة بالإنجليزية', 'Part name in English')}><input maxLength={255} dir="ltr" value={v.name_en} onChange={(e) => set({ name_en: e.target.value })} className={inputClass} /></Field>
          <Field label={text('رقم القطعة', 'Part number')} required error={wrongNumber ? text('بدون مسافات.', 'No spaces.') : undefined}><input required maxLength={100} dir="ltr" value={v.part_number} onChange={(e) => set({ part_number: e.target.value })} className={inputClass} /></Field>
          <Field label={text('الفئة', 'Category')} required><select value={v.category} onChange={(e) => set({ category: e.target.value as PartCategory })} className={inputClass}>{CATEGORIES.map((c) => <option key={c} value={c}>{categoryText(c, language)}</option>)}</select></Field>
          <Field label={text('الوحدة', 'Unit')} required><select value={v.unit} onChange={(e) => set({ unit: e.target.value })} className={inputClass}>{units.map((u) => <option key={u} value={u}>{displayPartUnitLabel(u, language)}</option>)}</select></Field>
          <Field label={text('الشركة المصنعة', 'Manufacturer')}><select value={v.manufacturer_id} disabled={!lists.data} onChange={(e) => set({ manufacturer_id: e.target.value })} className={inputClass}><option value="">{text('غير محددة', 'Not set')}</option>{lists.data?.manufacturers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        </div>
        <fieldset className="rounded-lg border border-slate-200 p-3">
          <legend className="px-1 text-sm font-semibold text-slate-700">{text('موديلات الأجهزة المتوافقة', 'Compatible device models')} ({models.length})</legend>
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} aria-label={text('بحث في الموديلات', 'Search models')} placeholder={text('ابحث بالموديل أو الشركة', 'Search by model or manufacturer')} className={filterClass} />
          <div className="mt-2 grid max-h-44 gap-x-4 overflow-y-auto sm:grid-cols-2">{shown.map((m) => <label key={m.id} className="flex min-h-9 cursor-pointer items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={models.includes(m.id)} onChange={() => setModels(models.includes(m.id) ? models.filter((id) => id !== m.id) : [...models, m.id])} className="h-4 w-4 accent-teal-700" /><bdi>{m.manufacturer_name} {m.name}</bdi></label>)}</div>
          {lists.data && !shown.length && <p className="py-2 text-sm text-slate-500">{text('لا توجد موديلات مطابقة.', 'No matching models.')}</p>}
        </fieldset>
        <Field label={text('الوصف', 'Description')}><textarea rows={3} maxLength={2000} dir="auto" value={v.description} onChange={(e) => set({ description: e.target.value })} className={inputClass} /></Field>
        <DialogActions submitLabel={text('حفظ القطعة', 'Save part')} busy={busy} disabled={!v.name.trim() || !v.part_number.trim() || wrongNumber || !lists.data} onCancel={onClose} />
      </form>
    </Dialog>
  )
}
