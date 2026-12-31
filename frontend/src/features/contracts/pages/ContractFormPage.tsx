import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Plus, X } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import LoadingState from '../../../components/ui/loading-state'
import UnsavedChanges from '../../../components/ui/UnsavedChanges'
import { Card, Field, Notice } from '../../../components/ui/form'
import { inputClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { displayDeviceName, displayHospitalName } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService, contractService } from '../../../services/contract.service'
import { referenceService } from '../../../services/reference.service'
import type { ContractType, MaintenanceContract } from '../../../types/contract.types'
import type { DeviceResponse } from '../../../types/device.types'
import { canCorrectMaintenanceRecord as canManage } from '../../../utils/maintenancePermissions'
import { useAuth } from '../../auth/context/AuthContext'
import DevicePicker from '../components/DevicePicker'
import TermFields from '../components/TermFields'
import { termForm, termInput, termProblem } from '../terms'
import { NoAccess } from '../components/bits'
import { companyName, fieldText, typeLabels, typeText } from '../labels'

export default function ContractFormPage() {
  const { contractId } = useParams()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const allowed = Boolean(user && canManage(user.role))
  const contract = useLoad(allowed && contractId ? contractId : null, () => contractService.get(contractId!))
  if (!allowed) return <NoAccess managersOnly />
  const title = contractId ? text('تعديل مسودة العقد', 'Edit draft contract') : text('عقد صيانة جديد', 'New maintenance contract')
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1000px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('عقود الصيانة', 'Maintenance contracts')} current={title} title={title} description={text('يُحفظ العقد كمسودة، ويصبح ساريًا بعد تسجيل التوقيع.', 'The contract is saved as a draft. It takes effect once its signature is recorded.')} />
      {contract.error ? <Notice tone="error">{apiErrorText(contract.error, language)}</Notice>
        : contractId && !contract.data ? <LoadingState variant="page" label={text('جارٍ تحميل العقد...', 'Loading the contract...')} />
        : contract.data && contract.data.status !== 'draft' ? <Notice tone="warning">{text('العقد الموقع لا يتغير إلا بملحق تعديل.', 'A signed contract is changed only by an amendment.')}</Notice>
        : <ContractForm key={contractId ?? 'new'} contract={contract.data} />}
    </main>
  )
}

function ContractForm({ contract }: { contract: MaintenanceContract | null }) {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [main, setMain] = useState({
    contract_number: contract?.contract_number ?? '', title: contract?.title ?? '', hospital_id: contract?.hospital.id ?? user?.hospital_id ?? '',
    company_id: contract?.company.id ?? params.get('company') ?? '', contract_type: contract?.contract_type ?? 'full_service' as ContractType,
    start_date: contract?.start_date ?? '', end_date: contract?.end_date ?? '', currency: contract?.currency ?? 'EGP', notes: contract?.notes ?? '',
  })
  const [terms, setTerms] = useState(() => termForm(contract))
  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [picking, setPicking] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [savedId, setSavedId] = useState<string | null>(null)
  const companies = useLoad('companies', companyService.all)
  const hospitals = useLoad(user?.role === 'admin' ? 'hospitals' : null, referenceService.hospitals)
  useEffect(() => { if (savedId) navigate(`/maintenance/contracts/${savedId}`, { replace: true }) }, [savedId, navigate])

  function set(change: Partial<typeof main>) { setMain({ ...main, ...change }); setDirty(true); setError(''); if (change.hospital_id) setDevices([]) }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const required = (['contract_number', 'title', 'hospital_id', 'company_id', 'start_date', 'end_date'] as const).filter((key) => !main[key].trim())
    const problem = required.length ? text('أكمل الحقول المطلوبة: ', 'Fill in the required fields: ') + required.map((key) => key === 'hospital_id' ? text('المستشفى', 'Hospital') : fieldText(key, language)).join(text('، ', ', '))
      : main.end_date < main.start_date ? text('لا يمكن أن ينتهي العقد قبل تاريخ بدايته.', 'The contract cannot end before it starts.')
      : !/^[A-Za-z]{3}$/.test(main.currency.trim()) ? text('العملة رمز من ثلاثة أحرف مثل EGP.', 'The currency is a three-letter code such as EGP.') : termProblem(terms, language)
    if (problem) { setError(problem); return }
    setBusy(true); setError('')
    try {
      const { hospital_id, ...rest } = main
      const input = { ...rest, notes: main.notes.trim() || null, ...termInput(terms) }
      const saved = contract ? await contractService.update(contract.id, input) : await contractService.create({ ...input, hospital_id, device_ids: devices.map((d) => d.id) })
      setDirty(false); setSavedId(saved.id)
    } catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }

  const input = (key: 'contract_number' | 'title' | 'start_date' | 'end_date' | 'currency', more: { type?: string; max?: number; ltr?: boolean } = {}) =>
    <Field label={fieldText(key, language)} required><input type={more.type ?? 'text'} maxLength={more.max} dir={more.ltr ? 'ltr' : 'auto'} value={main[key]} disabled={busy} onChange={(event) => set({ [key]: event.target.value })} className={inputClass} /></Field>

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-5">
      <UnsavedChanges when={dirty} />
      <Card title={text('بيانات العقد', 'Contract')}><div className="grid gap-4 p-5 sm:grid-cols-2">
        {input('contract_number', { max: 50, ltr: true })}{input('title', { max: 255 })}
        <Field label={text('المستشفى', 'Hospital')} required>
          {user?.role === 'admin' && !contract
            ? <select value={main.hospital_id} disabled={busy} onChange={(event) => set({ hospital_id: event.target.value })} className={inputClass}><option value="">{text('اختر المستشفى', 'Choose a hospital')}</option>{hospitals.data?.filter((h) => h.is_active).map((h) => <option key={h.id} value={h.id}>{displayHospitalName(h.name, language)}</option>)}</select>
            : <input disabled value={displayHospitalName(contract?.hospital.name ?? user?.hospital_name ?? '', language)} className={inputClass} />}
        </Field>
        <Field label={fieldText('company_id', language)} required hint={companies.data?.length === 0 ? text('أضف شركة صيانة أولًا من صفحة «شركات الصيانة».', 'Add a company first in “Maintenance companies”.') : undefined}>
          <select value={main.company_id} disabled={busy} onChange={(event) => set({ company_id: event.target.value })} className={inputClass}><option value="">{text('اختر الشركة', 'Choose a company')}</option>
            {contract && !companies.data?.some((c) => c.id === contract.company.id) && <option value={contract.company.id}>{companyName(contract.company, language)}</option>}
            {companies.data?.map((c) => <option key={c.id} value={c.id}>{companyName(c, language)}</option>)}</select>
        </Field>
        <Field label={fieldText('contract_type', language)} required><select value={main.contract_type} disabled={busy} onChange={(event) => set({ contract_type: event.target.value as ContractType })} className={inputClass}>{(Object.keys(typeLabels) as ContractType[]).map((id) => <option key={id} value={id}>{typeText(id, language)}</option>)}</select></Field>
        {input('currency', { max: 3, ltr: true })}{input('start_date', { type: 'date' })}{input('end_date', { type: 'date' })}
      </div></Card>
      <Card title={text('الشروط', 'Terms')}><div className="p-5"><TermFields form={terms} currency={main.currency} disabled={busy} onChange={(next) => { setTerms(next); setDirty(true); setError('') }} />
        <Field label={fieldText('notes', language)} hint={text('ملاحظات داخلية لا تُطبع في البروتوكول.', 'Internal: not printed in the protocol.')} className="mt-4"><textarea rows={2} maxLength={4000} dir="auto" value={main.notes} disabled={busy} onChange={(event) => set({ notes: event.target.value })} className={inputClass} /></Field></div></Card>
      {!contract && <Card title={text('الأجهزة المشمولة', 'Covered devices')} actions={<button type="button" disabled={!main.hospital_id || busy} className={secondaryButton} onClick={() => setPicking(true)}><Plus size={16} aria-hidden="true" />{text('إضافة أجهزة', 'Add devices')}</button>}>
        {devices.length === 0 ? <p className="p-5 text-sm text-slate-500">{text('يمكنك إضافة الأجهزة الآن أو لاحقًا من صفحة العقد.', 'Add devices now, or later on the contract page.')}</p>
          : <ul className="flex flex-wrap gap-2 p-5">{devices.map((d) => <li key={d.id} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 py-1.5 pe-1.5 ps-3 text-sm">{displayDeviceName(d.name, language)} <span dir="ltr" className="text-xs text-slate-500">{d.device_code}</span><button type="button" aria-label={text(`إزالة ${d.device_code}`, `Remove ${d.device_code}`)} onClick={() => { setDevices(devices.filter((x) => x.id !== d.id)); setDirty(true) }} className="grid h-8 w-8 place-items-center rounded-md text-slate-500 hover:bg-slate-200"><X size={14} /></button></li>)}</ul>}
      </Card>}
      {error && <Notice tone="error">{error}</Notice>}
      <div className="flex flex-wrap justify-end gap-2"><button type="button" className={secondaryButton} disabled={busy} onClick={() => navigate(contract ? `/maintenance/contracts/${contract.id}` : '/maintenance/contracts')}>{text('إلغاء', 'Cancel')}</button><button type="submit" className={primaryButton} disabled={busy || Boolean(contract && !dirty)}>{busy ? text('جارٍ الحفظ...', 'Saving...') : contract ? text('حفظ التغييرات', 'Save changes') : text('حفظ كمسودة', 'Save as draft')}</button></div>
      {picking && <DevicePicker hospitalId={main.hospital_id} exclude={devices.map((d) => d.id)} onClose={() => setPicking(false)} onChoose={(more) => { setDevices([...devices, ...more]); setDirty(true); setPicking(false) }} />}
    </form>
  )
}
