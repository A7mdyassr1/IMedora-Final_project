import { useState, type FormEvent } from 'react'

import { Dialog, DialogActions, Field, Notice } from '../../../components/ui/form'
import { inputClass, secondaryButton } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'
import { displayDeviceName } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import type { ContractTerms, CoveredDevice, MaintenanceContract, ProtocolState, Signatures } from '../../../types/contract.types'
import type { DeviceResponse } from '../../../types/device.types'
import { todayText } from '../../../utils/format'
import { fieldText } from '../labels'
import DevicePicker from './DevicePicker'
import TermFields from './TermFields'
import { termForm, termInput, termProblem } from '../terms'

function useSignatures(contract: MaintenanceContract) {
  return useState<Signatures>({
    signed_date: todayText(), first_party_name: contract.first_party_name ?? '', first_party_title: contract.first_party_title ?? '',
    second_party_name: contract.second_party_name ?? contract.company.contact_person ?? '', second_party_title: contract.second_party_title ?? '',
  })
}

function SignatureFields({ value, onChange, disabled }: { value: Signatures; onChange: (value: Signatures) => void; disabled: boolean }) {
  const { text } = useLanguage()
  const input = (key: keyof Signatures, label: string) => <Field label={label} required><input type={key === 'signed_date' ? 'date' : 'text'} max={key === 'signed_date' ? todayText() : undefined} maxLength={255} dir={key === 'signed_date' ? undefined : 'auto'} value={value[key]} disabled={disabled} onChange={(event) => onChange({ ...value, [key]: event.target.value })} className={inputClass} /></Field>
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div className="sm:col-span-2 sm:max-w-[calc(50%-0.5rem)]">{input('signed_date', text('تاريخ التوقيع', 'Signing date'))}</div>
      {input('first_party_name', text('الموقّع عن المستشفى', 'Signs for the hospital'))}{input('first_party_title', text('صفته', 'Their position'))}
      {input('second_party_name', text('الموقّع عن الشركة', 'Signs for the company'))}{input('second_party_title', text('صفته', 'Their position'))}
    </div>
  )
}
const incomplete = (value: Signatures) => Object.values(value).some((item) => !item.trim())

export function MissingList({ state }: { state: ProtocolState }) {
  const { language, text } = useLanguage()
  if (state.ready) return <Notice tone="success">{text('البيانات مكتملة، ويمكن توقيع العقد.', 'The data is complete. The contract can be signed.')}</Notice>
  return <Notice tone="warning"><p className="font-bold">{text('بيانات ناقصة تمنع إصدار النسخة النهائية:', 'Missing data blocks the final version:')}</p><ul className="mt-1 list-disc ps-5">{state.missing.map((item) => <li key={item.field}>{language === 'ar' ? item.label_ar : item.label_en}</li>)}</ul></Notice>
}

export function SignDialog({ contract, state, onClose }: { contract: MaintenanceContract; state: ProtocolState; onClose: () => void }) {
  const { language, text } = useLanguage()
  const [value, setValue] = useSignatures(contract)
  const [protocolLanguage, setProtocolLanguage] = useState(contract.protocol_language)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (incomplete(value)) { setError(text('أكمل تاريخ التوقيع وبيانات الموقعين.', 'Fill in the date and both signatories.')); return }
    setBusy(true); setError('')
    try { await contractService.sign(contract.id, { ...value, protocol_language: protocolLanguage }); onClose() }
    catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Dialog wide busy={busy} onClose={onClose} title={text('تسجيل توقيع العقد', 'Record the signature')} description={text('بعد التوقيع تُحفظ النسخة النهائية من البروتوكول ولا يمكن تغييرها. أي تغيير لاحق يكون بملحق.', 'After signing, the final protocol is stored and cannot be changed. Later changes need an amendment.')}>
      {!state.ready ? <><MissingList state={state} /><div className="flex justify-end pt-4"><button type="button" className={secondaryButton} onClick={onClose}>{text('إغلاق', 'Close')}</button></div></>
        : <form onSubmit={(event) => void submit(event)} noValidate className="space-y-4">
          <SignatureFields value={value} onChange={setValue} disabled={busy} />
          <Field label={text('لغة النسخة النهائية', 'Language of the final version')} className="sm:max-w-[calc(50%-0.5rem)]"><select value={protocolLanguage} disabled={busy} onChange={(event) => setProtocolLanguage(event.target.value === 'en' ? 'en' : 'ar')} className={inputClass}><option value="ar">العربية</option><option value="en">English</option></select></Field>
          {error && <Notice tone="error">{error}</Notice>}
          <DialogActions busy={busy} onCancel={onClose} submitLabel={text('تأكيد التوقيع', 'Confirm the signature')} />
        </form>}
    </Dialog>
  )
}

export function CancelDialog({ contract, onClose }: { contract: MaintenanceContract; onClose: () => void }) {
  const { language, text } = useLanguage()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!reason.trim()) { setError(text('اكتب سبب الإلغاء.', 'Enter the reason.')); return }
    setBusy(true)
    try { await contractService.cancel(contract.id, reason.trim()); onClose() } catch (failure) { setError(apiErrorText(failure, language)); setBusy(false) }
  }
  return (
    <Dialog busy={busy} onClose={onClose} title={text('إلغاء العقد؟', 'Cancel this contract?')} description={text('الإلغاء نهائي، ويبقى العقد وزياراته في السجل.', 'This is final. The contract and its visits stay on record.')}>
      <form onSubmit={(event) => void submit(event)} noValidate className="space-y-4">
        <Field label={text('سبب الإلغاء', 'Reason')} required><textarea rows={3} maxLength={2000} dir="auto" value={reason} disabled={busy} onChange={(event) => setReason(event.target.value)} className={inputClass} /></Field>
        {error && <Notice tone="error">{error}</Notice>}
        <DialogActions danger busy={busy} onCancel={onClose} submitLabel={text('إلغاء العقد', 'Cancel the contract')} />
      </form>
    </Dialog>
  )
}

export function AmendDialog({ contract, devices, onClose }: { contract: MaintenanceContract; devices: CoveredDevice[]; onClose: () => void }) {
  const { language, text } = useLanguage()
  const [signatures, setSignatures] = useSignatures(contract)
  const [description, setDescription] = useState('')
  const [title, setTitle] = useState(contract.title)
  const [endDate, setEndDate] = useState(contract.end_date)
  const [terms, setTerms] = useState(() => termForm(contract))
  const [added, setAdded] = useState<DeviceResponse[]>([])
  const [removed, setRemoved] = useState<string[]>([])
  const [picking, setPicking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    const before = { ...termInput(termForm(contract)), title: contract.title, end_date: contract.end_date } as Record<string, unknown>
    const after = { ...termInput(terms), title: title.trim(), end_date: endDate } as Record<string, unknown>
    const changes = Object.fromEntries(Object.entries(after).filter(([key, value]) => value !== before[key]))
    const emptied = Object.keys(changes).find((key) => changes[key] === null || changes[key] === '')
    const problem = !description.trim() ? text('اكتب موضوع الملحق.', 'Enter the subject of the amendment.') : incomplete(signatures) ? text('أكمل تاريخ التوقيع وبيانات الموقعين.', 'Fill in the date and both signatories.')
      : termProblem(terms, language) || (emptied ? text(`لا يمكن ترك «${fieldText(emptied, language)}» فارغًا في ملحق.`, `“${fieldText(emptied, language)}” cannot be left empty in an amendment.`) : '')
      || (!Object.keys(changes).length && !added.length && !removed.length ? text('لم يتغير أي شيء بعد.', 'Nothing has been changed yet.') : '')
    if (problem) { setError(problem); return }
    setBusy(true); setError('')
    try { await contractService.amend(contract.id, { ...signatures, description: description.trim(), changes: changes as ContractTerms, add_device_ids: added.map((d) => d.id), remove_device_ids: removed }); onClose() }
    catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }
  return (
    <Dialog wide busy={busy} onClose={onClose} title={text('ملحق تعديل', 'Amendment')} description={text('غيّر ما اتُّفق عليه فقط. يُحفظ الملحق مرقمًا وموقعًا ولا يمكن تغييره.', 'Change only what was agreed. The amendment is stored with its own number and cannot be changed.')}>
      <form onSubmit={(event) => void submit(event)} noValidate className="space-y-5">
        <Field label={text('موضوع الملحق', 'Subject of the amendment')} required><textarea rows={2} maxLength={2000} dir="auto" value={description} disabled={busy} onChange={(event) => setDescription(event.target.value)} className={inputClass} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={fieldText('title', language)}><input maxLength={255} dir="auto" value={title} disabled={busy} onChange={(event) => setTitle(event.target.value)} className={inputClass} /></Field>
          <Field label={fieldText('end_date', language)}><input type="date" min={contract.start_date} value={endDate} disabled={busy} onChange={(event) => setEndDate(event.target.value)} className={inputClass} /></Field>
        </div>
        <TermFields form={terms} onChange={setTerms} currency={contract.currency ?? 'EGP'} disabled={busy} />
        <fieldset className="rounded-lg border border-slate-200 p-4"><legend className="px-1 text-sm font-bold text-slate-700">{text('الأجهزة', 'Devices')}</legend>
          <ul className="space-y-1">
            {devices.map((d) => <li key={d.id}><label className="flex min-h-10 cursor-pointer items-center gap-3 text-sm"><input type="checkbox" checked={!removed.includes(d.id)} disabled={busy} onChange={() => setRemoved(removed.includes(d.id) ? removed.filter((id) => id !== d.id) : [...removed, d.id])} className="h-4 w-4 accent-teal-700" /><span className={removed.includes(d.id) ? 'text-slate-500 line-through' : ''}>{displayDeviceName(d.name, language)} <span dir="ltr" className="text-xs text-slate-500">{d.device_code}</span></span></label></li>)}
            {added.map((d) => <li key={d.id}><label className="flex min-h-10 cursor-pointer items-center gap-3 text-sm font-bold text-teal-800"><input type="checkbox" checked disabled={busy} onChange={() => setAdded(added.filter((x) => x.id !== d.id))} className="h-4 w-4 accent-teal-700" />{text('جديد: ', 'New: ')}{displayDeviceName(d.name, language)} <span dir="ltr" className="text-xs">{d.device_code}</span></label></li>)}
          </ul>
          <button type="button" className={`${secondaryButton} mt-3`} disabled={busy} onClick={() => setPicking(true)}>{text('إضافة أجهزة', 'Add devices')}</button>
        </fieldset>
        <SignatureFields value={signatures} onChange={setSignatures} disabled={busy} />
        {error && <Notice tone="error">{error}</Notice>}
        <DialogActions busy={busy} onCancel={onClose} submitLabel={text('حفظ الملحق', 'Save the amendment')} />
      </form>
      {picking && <DevicePicker hospitalId={contract.hospital.id} exclude={[...devices.map((d) => d.id), ...added.map((d) => d.id)]} onClose={() => setPicking(false)} onChoose={(more) => { setAdded([...added, ...more]); setPicking(false) }} />}
    </Dialog>
  )
}
