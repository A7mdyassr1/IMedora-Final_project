import { useState, type FormEvent } from 'react'

import { Dialog, DialogActions, Field, Notice } from '../../../components/ui/form'
import { inputClass } from '../../../components/ui/form-styles'
import { apiErrorText } from '../../../locales/apiErrors'
import { useLanguage } from '../../../locales/languageStore'
import { settingsService } from '../services/settingsService'
import type { HospitalRecord } from '../types'

/** A contract cannot be signed while its hospital has no address. */
export default function HospitalDialog({ hospital, onClose, onSaved }: { hospital: HospitalRecord; onClose: () => void; onSaved: () => void }) {
  const { language, text } = useLanguage()
  const [name, setName] = useState(hospital.name)
  const [address, setAddress] = useState(hospital.address ?? '')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) { setFailure(text('اسم المستشفى مطلوب.', 'Hospital name is required.')); return }
    setBusy(true); setFailure('')
    try { await settingsService.updateHospital(hospital.id, { name, address }); onSaved() }
    catch (reason) { setFailure(apiErrorText(reason, language)); setBusy(false) }
  }

  return (
    <Dialog title={text('تعديل بيانات المستشفى', 'Edit hospital')} onClose={onClose} busy={busy}>
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        {failure && <Notice tone="error">{failure}</Notice>}
        <Field label={text('اسم المستشفى', 'Hospital name')} required><input value={name} required maxLength={255} onChange={(event) => setName(event.target.value)} dir="auto" className={inputClass} /></Field>
        <Field label={text('العنوان', 'Address')} hint={text('يُطبع في عقود الصيانة، ولا يمكن توقيع عقد بدونه.', 'Printed on maintenance contracts. A contract cannot be signed without it.')}><textarea value={address} rows={3} maxLength={500} onChange={(event) => setAddress(event.target.value)} dir="auto" className={inputClass} /></Field>
        <DialogActions submitLabel={text('حفظ', 'Save')} busy={busy} onCancel={onClose} />
      </form>
    </Dialog>
  )
}
