import LoadingState from '../../../components/ui/loading-state'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Building2, Check, MapPin, Pencil, Plus, RotateCw, Search, Trash2, X } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import HospitalDialog from '../components/HospitalDialog'
import { settingsService } from '../services/settingsService'
import type { CurrentOrganization, DepartmentRecord, HospitalRecord, LocationInput, LocationRecord } from '../types'
import { canManageSystemSettings } from '../../adminPermissions'
import { ApiError } from '../../../services/apiClient'

type Tab = 'organization' | 'departments' | 'locations'
type Editor = { kind: 'department'; item?: DepartmentRecord } | { kind: 'location'; item?: LocationRecord } | null

export default function OrganizationAdminPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const [tab, setTab] = useState<Tab>('organization')
  const [organization, setOrganization] = useState<CurrentOrganization | null>(null)
  const [orgName, setOrgName] = useState('')
  const [hospitals, setHospitals] = useState<HospitalRecord[]>([])
  const [departments, setDepartments] = useState<DepartmentRecord[]>([])
  const [locations, setLocations] = useState<LocationRecord[]>([])
  const [departmentQuery, setDepartmentQuery] = useState('')
  const [locationQuery, setLocationQuery] = useState('')
  const [departmentHospitalFilter, setDepartmentHospitalFilter] = useState('all')
  const [locationHospitalFilter, setLocationHospitalFilter] = useState('all')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editor, setEditor] = useState<Editor>(null)
  const [hospitalEditor, setHospitalEditor] = useState<HospitalRecord | null>(null)

  const load = useCallback(async () => {
    if (!canManageSystemSettings(user?.role)) return
    setError('')
    try {
      const [org, dept, loc, hosp] = await Promise.all([
        settingsService.getOrganization(), settingsService.listDepartments(), settingsService.listLocations(), settingsService.listHospitals(),
      ])
      setOrganization(org)
      setOrgName(org.name)
      setDepartments(dept)
      setLocations(loc)
      setHospitals(hosp)
    } catch {
      setError(text('تعذر تحميل بيانات المؤسسة.', 'Could not load organization data.'))
    } finally { setLoading(false) }
  }, [text, user?.role])
  useEffect(() => { if (canManageSystemSettings(user?.role)) void Promise.resolve().then(load) }, [load, user?.role])

  if (!canManageSystemSettings(user?.role)) return <main dir={direction} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">{text('تتطلب إدارة المؤسسة صلاحية مسؤول النظام.', 'Organization administration requires administrator access.')}</main>

  async function saveOrganization(event: FormEvent) {
    event.preventDefault()
    if (!orgName.trim()) { setError(text('اسم المؤسسة مطلوب.', 'Organization name is required.')); return }
    setSaving(true); setError(''); setNotice('')
    try {
      const updated = await settingsService.updateOrganization(orgName)
      setOrganization(updated)
      setOrgName(updated.name)
      setNotice(text('تم حفظ اسم المؤسسة.', 'Organization name saved.'))
    } catch (reason) {
      setError(serviceError(reason, text))
    } finally { setSaving(false) }
  }

  async function saveStructure(input: { name: string; hospital_id: string } | LocationInput) {
    setSaving(true); setError(''); setNotice('')
    try {
      if (editor?.kind === 'department') {
        const value = input as { name: string; hospital_id: string }
        if (editor.item) await settingsService.updateDepartment(editor.item.id, value.name)
        else await settingsService.createDepartment(value)
        setNotice(editor.item ? text('تم تحديث القسم.', 'Department updated.') : text('تمت إضافة القسم.', 'Department added.'))
      } else if (editor?.kind === 'location') {
        const value = input as LocationInput
        if (editor.item) await settingsService.updateLocation(editor.item.id, value)
        else await settingsService.createLocation(value)
        setNotice(editor.item ? text('تم تحديث الموقع.', 'Location updated.') : text('تمت إضافة الموقع.', 'Location added.'))
      }
      setEditor(null)
      await load()
    } catch (reason) {
      setError(serviceError(reason, text))
    } finally { setSaving(false) }
  }

  async function removeStructure(kind: 'department' | 'location', item: DepartmentRecord | LocationRecord) {
    const label = kind === 'department' ? (item as DepartmentRecord).name : locationLabel(item as LocationRecord)
    if (!window.confirm(text(`هل تريد حذف «${label}»؟`, `Delete "${label}"?`))) return
    setSaving(true); setError(''); setNotice('')
    try {
      if (kind === 'department') await settingsService.deleteDepartment(item.id)
      else await settingsService.deleteLocation(item.id)
      setNotice(kind === 'department' ? text('تم حذف القسم.', 'Department deleted.') : text('تم حذف الموقع.', 'Location deleted.'))
      await load()
    } catch (reason) {
      setError(serviceError(reason, text))
    } finally { setSaving(false) }
  }

  const hospitalName = (id: string) => hospitals.find((item) => item.id === id)?.name ?? '—'
  const filteredDepartments = departments.filter((item) =>
    (departmentHospitalFilter === 'all' || item.hospital_id === departmentHospitalFilter) && item.name.toLocaleLowerCase().includes(departmentQuery.trim().toLocaleLowerCase()),
  )
  const filteredLocations = locations.filter((item) =>
    (locationHospitalFilter === 'all' || item.hospital_id === locationHospitalFilter) && locationLabel(item).toLocaleLowerCase().includes(locationQuery.trim().toLocaleLowerCase()),
  )
  const tabs: { id: Tab; label: string; icon: typeof Building2; count?: number }[] = [
    { id: 'organization', label: text('المؤسسة والمستشفى', 'Organization & hospital'), icon: Building2 },
    { id: 'departments', label: text('الأقسام', 'Departments'), icon: Building2, count: departments.length },
    { id: 'locations', label: text('المواقع', 'Locations'), icon: MapPin, count: locations.length },
  ]

  return <main dir={direction} className="mx-auto flex min-h-full w-full max-w-[1500px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader section={text('إدارة النظام', 'System')} current={text('إدارة المؤسسة', 'Organization administration')} title={text('إدارة المؤسسة', 'Organization administration')} description={text('إدارة الملف التعريفي للمؤسسة والأقسام والمواقع.', 'Manage the organization profile, departments, and locations.')} />
    {notice && <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800">{notice}</p>}
    {error && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}<button type="button" onClick={() => { setLoading(true); void load() }} className="inline-flex min-h-9 items-center gap-1 font-bold"><RotateCw size={16} />{text('إعادة المحاولة', 'Retry')}</button></div>}
    <nav aria-label={text('أقسام الإدارة', 'Administration sections')} className="flex gap-2 overflow-x-auto rounded-xl border border-slate-200 bg-white p-2">
      {tabs.map(({ id, label, icon: Icon, count }) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={`inline-flex min-h-11 shrink-0 items-center gap-2 rounded-lg px-4 text-sm font-bold ${tab === id ? 'bg-[#e8f8f6] text-[#0e7560]' : 'text-slate-600 hover:bg-slate-50'}`}><Icon size={18} aria-hidden="true" />{label}{count !== undefined && <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs">{count}</span>}</button>)}
    </nav>

    {loading ? <LoadingState label={text('جارٍ تحميل البيانات...', 'Loading data...')} className="rounded-xl border border-slate-200 bg-white" /> : <>
      {tab === 'organization' && <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(300px,0.85fr)]">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
          <SectionHeading title={text('الملف التعريفي للمؤسسة', 'Organization profile')} description={text('بيانات المؤسسة مستقلة عن بيانات المستشفى.', 'Organization identity is separate from hospital identity.')} />
          {organization && <form onSubmit={(event) => void saveOrganization(event)} className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-semibold text-slate-700 sm:col-span-2">{text('اسم المؤسسة', 'Organization name')}<input value={orgName} onChange={(event) => setOrgName(event.target.value)} maxLength={120} required className="mt-1.5 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm" /></label>
            <ReadOnlyField label={text('رمز المؤسسة', 'Organization code')} value={organization.code} />
            <ReadOnlyField label={text('حالة الحساب', 'Account status')} value={organization.is_active ? text('نشط', 'Active') : text('غير نشط', 'Inactive')} />
            <div className="flex flex-wrap items-center gap-3 sm:col-span-2"><button type="submit" disabled={saving || orgName.trim() === organization.name} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white disabled:opacity-70"><Check size={16} />{saving ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ', 'Save')}</button></div>
          </form>}
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
          <SectionHeading title={text('المستشفيات', 'Hospitals')} description={text('المستشفيات التابعة للمؤسسة.', 'Hospitals of this organization.')} />
          <ul className="space-y-3">{hospitals.map((hospital) => <li key={hospital.id} className="rounded-xl border border-teal-200 bg-teal-50 p-4">
            <div className="flex items-start justify-between gap-3"><h3 className="text-base font-extrabold text-[#173b50]">{hospital.name}</h3><button type="button" aria-label={`${text('تعديل', 'Edit')} ${hospital.name}`} onClick={() => setHospitalEditor(hospital)} className="grid size-9 shrink-0 place-items-center rounded-lg border border-teal-200 bg-white text-teal-800 hover:bg-teal-100"><Pencil size={16} /></button></div>
            <p className="mt-1 text-xs text-slate-600"><span dir="ltr" className="font-mono font-bold">{hospital.code}</span> · {hospital.is_active ? text('نشط', 'Active') : text('غير نشط', 'Inactive')}{hospital.address && ` · ${hospital.address}`}</p>
          </li>)}</ul>
        </section>
        <section className="grid gap-3 sm:grid-cols-2 xl:col-span-2">
          <SummaryCard label={text('الأقسام', 'Departments')} count={departments.length} icon={Building2} />
          <SummaryCard label={text('المواقع', 'Locations')} count={locations.length} icon={MapPin} />
        </section>
      </div>}

      {tab === 'departments' && <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4"><SectionHeading title={text('الأقسام', 'Departments')} description={text('أقسام مستشفيات المؤسسة.', "Departments of the organization's hospitals.")} /><button type="button" onClick={() => setEditor({ kind: 'department' })} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white"><Plus size={16} />{text('إضافة قسم', 'Add department')}</button></div>
        <SearchAndHospitalFilter query={departmentQuery} onQuery={setDepartmentQuery} filter={departmentHospitalFilter} onFilter={setDepartmentHospitalFilter} hospitals={hospitals} text={text} />
        {filteredDepartments.length ? <div className="mt-4 overflow-x-auto rounded-lg border border-slate-200"><table className="w-full min-w-[620px] text-start text-sm"><thead className="bg-slate-50 text-xs text-slate-500"><tr><th className="px-4 py-3">{text('اسم القسم', 'Department')}</th><th className="px-4 py-3">{text('المستشفى', 'Hospital')}</th><th className="px-4 py-3">{text('الإجراءات', 'Actions')}</th></tr></thead><tbody className="divide-y divide-slate-100">{filteredDepartments.map((item) => <tr key={item.id}><td className="px-4 py-3 font-semibold text-slate-800">{item.name}</td><td className="px-4 py-3">{hospitalName(item.hospital_id)}</td><td className="px-4 py-3"><RecordActions text={text} disabled={saving} onEdit={() => setEditor({ kind: 'department', item })} onDelete={() => void removeStructure('department', item)} /></td></tr>)}</tbody></table></div> : <EmptyState title={departmentQuery ? text('لا توجد أقسام مطابقة', 'No matching departments') : text('لا توجد أقسام بعد', 'No departments yet')} description={text('أضف قسمًا لبدء إدارة أقسام المستشفى.', 'Add a department to start managing hospital departments.')} action={text('إضافة قسم', 'Add department')} onAction={() => setEditor({ kind: 'department' })} />}
      </section>}

      {tab === 'locations' && <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4"><SectionHeading title={text('المواقع', 'Locations')} description={text('مواقع مستشفيات المؤسسة.', "Locations of the organization's hospitals.")} /><button type="button" onClick={() => setEditor({ kind: 'location' })} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white"><Plus size={16} />{text('إضافة موقع', 'Add location')}</button></div>
        <SearchAndHospitalFilter query={locationQuery} onQuery={setLocationQuery} filter={locationHospitalFilter} onFilter={setLocationHospitalFilter} hospitals={hospitals} text={text} />
        {filteredLocations.length ? <div className="mt-4 overflow-x-auto rounded-lg border border-slate-200"><table className="w-full min-w-[760px] text-start text-sm"><thead className="bg-slate-50 text-xs text-slate-500"><tr>{[text('المبنى', 'Building'), text('الطابق', 'Floor'), text('الغرفة', 'Room'), text('المستشفى', 'Hospital'), text('الإجراءات', 'Actions')].map((label) => <th key={label} className="px-4 py-3">{label}</th>)}</tr></thead><tbody className="divide-y divide-slate-100">{filteredLocations.map((item) => <tr key={item.id}><td className="px-4 py-3">{item.building ?? '—'}</td><td className="px-4 py-3">{item.floor ?? '—'}</td><td className="px-4 py-3">{item.room ?? '—'}</td><td className="px-4 py-3">{hospitalName(item.hospital_id)}</td><td className="px-4 py-3"><RecordActions text={text} disabled={saving} onEdit={() => setEditor({ kind: 'location', item })} onDelete={() => void removeStructure('location', item)} /></td></tr>)}</tbody></table></div> : <EmptyState title={locationQuery ? text('لا توجد مواقع مطابقة', 'No matching locations') : text('لا توجد مواقع بعد', 'No locations yet')} description={text('أضف موقعًا باستخدام المبنى أو الطابق أو الغرفة.', 'Add a location using a building, floor, or room.')} action={text('إضافة موقع', 'Add location')} onAction={() => setEditor({ kind: 'location' })} />}
      </section>}
    </>}
    {hospitalEditor && <HospitalDialog hospital={hospitalEditor} onClose={() => setHospitalEditor(null)} onSaved={() => { setHospitalEditor(null); setNotice(text('تم حفظ بيانات المستشفى.', 'Hospital saved.')); void load() }} />}
    {editor && <StructureDialog editor={editor} hospitals={hospitals} saving={saving} direction={direction} text={text} onClose={() => setEditor(null)} onSave={(value) => void saveStructure(value)} />}
  </main>
}

function locationLabel(item: LocationRecord) { return [item.building, item.floor, item.room].filter(Boolean).join(' ') }

function serviceError(reason: unknown, text: (ar: string, en: string) => string) {
  if (reason instanceof ApiError) {
    if (reason.status === 409) return text(`تعذر تنفيذ التغيير: ${reason.message}`, `The change was refused: ${reason.message}`)
    if (reason.status === 403) return text('لا تملك صلاحية تنفيذ هذا التغيير.', 'You do not have permission to make this change.')
    if (reason.status === 0) return text('تعذر الوصول إلى الخادم.', 'The server could not be reached.')
    return text(`تعذر الحفظ: ${reason.message}`, `Could not save: ${reason.message}`)
  }
  return text('تعذر حفظ التغيير.', 'Could not save the change.')
}

function SectionHeading({ title, description }: { title: string; description: string }) {
  return <header className="mb-5 min-w-0"><h2 className="text-lg font-extrabold text-[#173b50]">{title}</h2><p className="mt-1 max-w-3xl text-sm leading-6 text-slate-500">{description}</p></header>
}

function ReadOnlyField({ label, value }: { label: string; value: string }) {
  return <div><span className="text-xs font-bold text-slate-500">{label}</span><p className="mt-1.5 min-h-11 rounded-lg bg-slate-50 px-3 py-3 text-sm font-semibold text-slate-800">{value}</p></div>
}

function SummaryCard({ label, count, icon: Icon }: { label: string; count: number; icon: typeof Building2 }) {
  return <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4"><span className="grid size-10 place-items-center rounded-lg bg-teal-50 text-teal-800"><Icon size={18} aria-hidden="true" /></span><div><p className="text-xs font-semibold text-slate-500">{label}</p><p className="mt-0.5 text-xl font-extrabold text-slate-800">{count}</p></div></div>
}

function SearchAndHospitalFilter({ query, onQuery, filter, onFilter, hospitals, text }: { hospitals: HospitalRecord[]; query: string; onQuery: (value: string) => void; filter: string; onFilter: (value: string) => void; text: (ar: string, en: string) => string }) {
  return <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(220px,280px)]"><label className="relative block"><span className="sr-only">{text('البحث', 'Search')}</span><Search size={16} aria-hidden="true" className="absolute start-3 top-3.5 text-slate-400" /><input value={query} onChange={(event) => onQuery(event.target.value)} placeholder={text('ابحث بالاسم أو تفاصيل الموقع', 'Search by name or location details')} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white ps-9 pe-3 text-sm" /></label><label className="block"><span className="sr-only">{text('تصفية حسب المستشفى', 'Filter by hospital')}</span><select value={filter} onChange={(event) => onFilter(event.target.value)} className="min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm"><option value="all">{text('جميع المستشفيات', 'All hospitals')}</option>{hospitals.map((hospital) => <option key={hospital.id} value={hospital.id}>{hospital.name}</option>)}</select></label></div>
}

function RecordActions({ text, disabled, onEdit, onDelete }: { text: (ar: string, en: string) => string; disabled: boolean; onEdit: () => void; onDelete: () => void }) {
  return <div className="flex gap-2"><button type="button" disabled={disabled} aria-label={text('تعديل', 'Edit')} onClick={onEdit} className="grid size-9 place-items-center rounded-lg border border-slate-200 text-teal-800 hover:bg-teal-50 disabled:opacity-70"><Pencil size={16} /></button><button type="button" disabled={disabled} aria-label={text('حذف', 'Delete')} onClick={onDelete} className="grid size-9 place-items-center rounded-lg border border-slate-200 text-rose-700 hover:bg-rose-50 disabled:opacity-70"><Trash2 size={16} /></button></div>
}

function EmptyState({ title, description, action, onAction }: { title: string; description: string; action: string; onAction: () => void }) {
  return <div className="mt-4 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-5 py-10 text-center"><h3 className="text-sm font-extrabold text-slate-800">{title}</h3><p className="mx-auto mt-1 max-w-lg text-sm leading-6 text-slate-500">{description}</p><button type="button" onClick={onAction} className="mt-4 inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white"><Plus size={16} />{action}</button></div>
}

function StructureDialog({ editor, hospitals, saving, direction, text, onClose, onSave }: {
  editor: Exclude<Editor, null>
  hospitals: HospitalRecord[]
  saving: boolean
  direction: 'rtl' | 'ltr'
  text: (ar: string, en: string) => string
  onClose: () => void
  onSave: (value: { name: string; hospital_id: string } | LocationInput) => void
}) {
  const department = editor.kind === 'department'
  const [hospitalId, setHospitalId] = useState(editor.item?.hospital_id ?? (hospitals.length === 1 ? hospitals[0].id : ''))
  const [name, setName] = useState(department ? editor.item?.name ?? '' : '')
  const [building, setBuilding] = useState(editor.kind === 'location' ? editor.item?.building ?? '' : '')
  const [floor, setFloor] = useState(editor.kind === 'location' ? editor.item?.floor ?? '' : '')
  const [room, setRoom] = useState(editor.kind === 'location' ? editor.item?.room ?? '' : '')
  const [error, setError] = useState('')
  function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    if (department && !name.trim()) { setError(text('اسم القسم مطلوب.', 'Department name is required.')); return }
    if (!department && !building.trim() && !floor.trim() && !room.trim()) { setError(text('أدخل المبنى أو الطابق أو الغرفة على الأقل.', 'Enter at least a building, floor, or room.')); return }
    if (department) onSave({ name: name.trim(), hospital_id: hospitalId })
    else onSave({ hospital_id: hospitalId, building: building.trim() || null, floor: floor.trim() || null, room: room.trim() || null })
  }
  const inputClass = 'mt-1.5 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm'
  const title = department ? (editor.item ? text('تعديل القسم', 'Edit department') : text('إضافة قسم', 'Add department')) : (editor.item ? text('تعديل الموقع', 'Edit location') : text('إضافة موقع', 'Add location'))
  return <div className="fixed inset-0 z-[150] grid place-items-center bg-slate-950/50 p-4"><section role="dialog" aria-modal="true" aria-labelledby="organization-editor-title" dir={direction} className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-5 shadow-xl sm:p-6"><div className="flex items-start justify-between gap-3"><div><h2 id="organization-editor-title" className="text-lg font-extrabold text-[#173b50]">{title}</h2></div><button type="button" onClick={onClose} aria-label={text('إغلاق', 'Close')} className="grid size-9 shrink-0 place-items-center rounded-lg border border-slate-200 text-slate-600"><X size={18} /></button></div><form onSubmit={submit} className="mt-5 space-y-3"><label className="block text-sm font-semibold text-slate-700">{text('المستشفى', 'Hospital')}<select required disabled={Boolean(editor.item)} value={hospitalId} onChange={(event) => setHospitalId(event.target.value)} className={inputClass}><option value="">{text('اختر المستشفى', 'Select a hospital')}</option>{hospitals.map((hospital) => <option key={hospital.id} value={hospital.id}>{hospital.name}</option>)}</select></label>{department ? <label className="block text-sm font-semibold text-slate-700">{text('اسم القسم', 'Department name')}<input autoFocus value={name} onChange={(event) => setName(event.target.value)} maxLength={120} className={inputClass} required /></label> : <div className="grid gap-3 sm:grid-cols-3">{[[text('المبنى', 'Building'), building, setBuilding], [text('الطابق', 'Floor'), floor, setFloor], [text('الغرفة', 'Room'), room, setRoom]].map(([label, value, setter]) => <label key={String(label)} className="block text-sm font-semibold text-slate-700">{String(label)}<input autoFocus={label === text('المبنى', 'Building')} value={String(value)} onChange={(event) => (setter as (value: string) => void)(event.target.value)} maxLength={80} className={inputClass} /></label>)}</div>}{error && <p role="alert" className="text-sm font-medium text-rose-700">{error}</p>}<div className="flex justify-end gap-2 pt-2"><button type="button" onClick={onClose} className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 px-4 text-sm font-bold">{text('إلغاء', 'Cancel')}</button><button type="submit" disabled={saving} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white disabled:opacity-70">{saving ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ', 'Save')}</button></div></form></section></div>
}
