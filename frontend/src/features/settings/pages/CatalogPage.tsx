import { useState, type FormEvent } from 'react'
import { Library, Pencil, Plus, Trash2 } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable, { type Column } from '../../../components/ui/DataTable'
import LoadingState from '../../../components/ui/loading-state'
import { Card, Dialog, DialogActions, EmptyState, Field, Notice, Tabs } from '../../../components/ui/form'
import { inputClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayDeviceCategory, displayMaintenanceType } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { canCreateMaintenanceType } from '../../../utils/maintenancePermissions'
import { canManageCatalog } from '../../adminPermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { NoAccess } from '../../contracts/components/bits'
import { catalogService, type CatalogKind } from '../services/systemAdminService'

type Tab = 'maintenance-types' | CatalogKind
interface Row { id: string; name: string; manufacturer?: string; category?: string }

/** The lists that devices and maintenance records choose from. A new installation starts with all of them empty. */
export default function CatalogPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [tab, setTab] = useState<Tab>('maintenance-types')
  const [editing, setEditing] = useState<Row | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Row | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const [notice, setNotice] = useState('')
  const allowed = canManageCatalog(user?.role)
  const { data, loading, error, reload } = useLoad(allowed ? 'catalog' : null, async () => {
    const [types, categories, manufacturers, models] = await Promise.all([
      catalogService.types(), catalogService.categories(), catalogService.manufacturers(), catalogService.models(),
    ])
    return { types, categories, manufacturers, models }
  })
  if (!allowed || !user) return <NoAccess managersOnly />

  const isType = tab === 'maintenance-types'
  const canAdd = !isType || canCreateMaintenanceType(user.role)
  const rows: Row[] = !data ? [] : isType ? data.types : tab === 'device-categories' ? data.categories : tab === 'manufacturers' ? data.manufacturers
    : data.models.map((m) => ({ id: m.id, name: m.name, manufacturer: m.manufacturer_name, category: m.category_name }))
  const shownName = (row: Row) => isType ? displayMaintenanceType(row.name, language) : tab === 'device-categories' ? displayDeviceCategory(row.name, language) : row.name
  const addLabel = {
    'maintenance-types': text('إضافة نوع صيانة', 'Add maintenance type'), 'device-categories': text('إضافة فئة', 'Add category'),
    manufacturers: text('إضافة شركة مصنّعة', 'Add manufacturer'), 'device-models': text('إضافة موديل', 'Add model'),
  }[tab]
  const modelNeeds = tab === 'device-models' && data !== null && (!data.manufacturers.length || !data.categories.length)

  async function run(task: () => Promise<unknown>, done: string) {
    setBusy(true); setFailure(''); setNotice('')
    try {
      await task()
      setEditing(null); setDeleting(null); setNotice(done); reload()
    } catch (reason) { setFailure(apiErrorText(reason, language)) } finally { setBusy(false) }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const name = String(form.get('name') ?? '').trim()
    if (!name) { setFailure(text('اكتب الاسم.', 'Enter a name.')); return }
    void run(() => {
      if (tab === 'maintenance-types') return catalogService.createType(name)
      if (editing !== 'new' && editing) return catalogService.rename(tab, editing.id, name)
      return catalogService.create(tab, tab === 'device-models'
        ? { name, manufacturer_id: String(form.get('manufacturer_id')), device_category_id: String(form.get('device_category_id')) } : { name })
    }, text('تم الحفظ.', 'Saved.'))
  }
  const change = (next: Tab) => { setTab(next); setFailure(''); setNotice('') }
  const close = () => { setEditing(null); setDeleting(null); setFailure('') }

  const columns: Column<Row>[] = [{ key: 'name', heading: true, label: text('الاسم', 'Name'), render: (row) => <span className="font-semibold">{shownName(row)}</span> }]
  if (tab === 'device-models') columns.push(
    { key: 'manufacturer', label: text('الشركة المصنّعة', 'Manufacturer'), render: (row) => row.manufacturer },
    { key: 'category', label: text('الفئة', 'Category'), render: (row) => displayDeviceCategory(row.category ?? '', language) })
  if (!isType) columns.push({ key: 'actions', end: true, label: text('الإجراءات', 'Actions'), render: (row) => (
    <span className="inline-flex gap-2">
      <button type="button" className="grid size-9 place-items-center rounded-lg border border-slate-200 text-teal-800 hover:bg-teal-50" aria-label={`${text('تعديل', 'Edit')} ${shownName(row)}`} onClick={() => { setFailure(''); setEditing(row) }}><Pencil size={16} /></button>
      <button type="button" className="grid size-9 place-items-center rounded-lg border border-slate-200 text-rose-700 hover:bg-rose-50" aria-label={`${text('حذف', 'Delete')} ${shownName(row)}`} onClick={() => { setFailure(''); setDeleting(row) }}><Trash2 size={16} /></button>
    </span>) })

  const add = canAdd && <button type="button" className={primaryButton} disabled={!data || modelNeeds} onClick={() => { setFailure(''); setEditing('new') }}><Plus size={18} aria-hidden="true" />{addLabel}</button>
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1200px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('إدارة النظام', 'System')} current={text('القوائم الأساسية', 'Catalog')} title={text('القوائم الأساسية', 'Catalog')}
        description={text('أنواع الصيانة وفئات الأجهزة والشركات المصنّعة والموديلات التي تُختار عند إضافة جهاز أو تسجيل صيانة.', 'Maintenance types, device categories, manufacturers and models, chosen when a device is added or maintenance is recorded.')} actions={add} />
      {notice && <Notice tone="success">{notice}</Notice>}
      <Card>
        <Tabs<Tab> label={text('القوائم', 'Lists')} value={tab} onChange={change} tabs={[
          { id: 'maintenance-types', label: text('أنواع الصيانة', 'Maintenance types'), count: data?.types.length },
          { id: 'device-categories', label: text('فئات الأجهزة', 'Device categories'), count: data?.categories.length },
          { id: 'manufacturers', label: text('الشركات المصنّعة', 'Manufacturers'), count: data?.manufacturers.length },
          { id: 'device-models', label: text('الموديلات', 'Models'), count: data?.models.length },
        ]} />
        {loading && !data ? <LoadingState label={text('جارٍ تحميل القوائم...', 'Loading the lists...')} count={4} />
          : error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice></div>
          : <>
            {modelNeeds && <div className="p-5"><Notice tone="info">{text('أضف فئة وشركة مصنّعة أولًا، ثم أضف الموديل.', 'Add a category and a manufacturer first, then the model.')}</Notice></div>}
            {rows.length ? <DataTable label={addLabel} columns={columns} rows={rows} rowKey={(row) => row.id} />
              : <EmptyState icon={<Library size={20} />} title={text('القائمة فارغة', 'This list is empty')}
                  hint={isType ? text('لا يمكن تسجيل صيانة أو جدولتها قبل إضافة نوع. ابدأ بالنوعين preventive (وقائية) و corrective (تصحيحية).', 'Maintenance cannot be recorded or scheduled before a type exists. Start with "preventive" and "corrective".') : undefined} />}
          </>}
      </Card>
      {editing && data && (
        <Dialog title={editing === 'new' ? addLabel : text('تعديل الاسم', 'Rename')} onClose={close} busy={busy}>
          <form onSubmit={submit} className="space-y-4">
            {failure && <Notice tone="error">{failure}</Notice>}
            <Field label={text('الاسم', 'Name')} required hint={isType ? text('مثل preventive أو corrective. لا يمكن تعديل النوع أو حذفه بعد إضافته.', 'For example preventive or corrective. A type cannot be changed or deleted later.') : undefined}>
              <input name="name" required maxLength={isType ? 50 : 255} defaultValue={editing === 'new' ? '' : editing.name} list={isType ? 'standard-maintenance-types' : undefined} dir="auto" className={inputClass} />
            </Field>
            {isType && <datalist id="standard-maintenance-types"><option value="preventive" /><option value="corrective" /></datalist>}
            {tab === 'device-models' && editing === 'new' && <>
              <Field label={text('الشركة المصنّعة', 'Manufacturer')} required><select name="manufacturer_id" required defaultValue="" className={inputClass}><option value="" disabled>{text('اختر', 'Select')}</option>{data.manufacturers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
              <Field label={text('الفئة', 'Category')} required><select name="device_category_id" required defaultValue="" className={inputClass}><option value="" disabled>{text('اختر', 'Select')}</option>{data.categories.map((c) => <option key={c.id} value={c.id}>{displayDeviceCategory(c.name, language)}</option>)}</select></Field>
            </>}
            <DialogActions submitLabel={text('حفظ', 'Save')} busy={busy} onCancel={close} />
          </form>
        </Dialog>
      )}
      {deleting && !isType && (
        <Dialog title={text('حذف العنصر', 'Delete entry')} description={text(`سيُحذف «${shownName(deleting)}». لا يمكن حذف عنصر مستخدم.`, `"${shownName(deleting)}" will be deleted. An entry in use cannot be deleted.`)} onClose={close} busy={busy}>
          {failure && <Notice tone="error">{failure}</Notice>}
          <DialogActions danger submitLabel={text('حذف', 'Delete')} busy={busy} onCancel={close} onSubmit={() => void run(() => catalogService.remove(tab as CatalogKind, deleting.id), text('تم الحذف.', 'Deleted.'))} />
        </Dialog>
      )}
    </main>
  )
}
