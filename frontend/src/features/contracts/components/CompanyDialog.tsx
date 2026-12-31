import { useState, type FormEvent } from 'react'

import ImagePicker, { type ImageChange } from '../../../components/ui/ImagePicker'
import { Dialog, DialogActions, Field, Notice } from '../../../components/ui/form'
import { inputClass } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService } from '../../../services/contract.service'
import type { MaintenanceCompany } from '../../../types/contract.types'
import { CompanyLogo } from './bits'

const FIELDS = ['name_ar', 'name_en', 'phone', 'email', 'contact_person', 'address', 'commercial_register', 'tax_number', 'specialities', 'notes'] as const
type Form = Record<(typeof FIELDS)[number], string>

export default function CompanyDialog({ company, onClose, onSaved }: { company: MaintenanceCompany | null; onClose: () => void; onSaved: (company: MaintenanceCompany) => void }) {
  const { language, text } = useLanguage()
  const [saved, setSaved] = useState(company)
  const [form, setForm] = useState<Form>(() => Object.fromEntries(FIELDS.map((key) => [key, company?.[key] ?? ''])) as Form)
  const [logo, setLogo] = useState<ImageChange>(undefined)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!form.name_ar.trim()) { setError(text('اكتب اسم الشركة بالعربية.', 'Enter the company name in Arabic.')); return }
    setBusy(true); setError('')
    try {
      const input = Object.fromEntries(FIELDS.map((key) => [key, form[key].trim() || null]))
      let result = saved ? await companyService.update(saved.id, input) : await companyService.create(input)
      setSaved(result) // if the logo is refused, saving again must not add the company twice
      if (logo !== undefined) result = await companyService.setLogo(result.id, logo)
      onSaved(result)
    } catch (reason) { setError(apiErrorText(reason, language)); setBusy(false) }
  }

  const field = (key: keyof Form, label: string, more: { required?: boolean; hint?: string; ltr?: boolean; long?: boolean; max?: number; type?: string } = {}) => (
    <Field label={label} required={more.required} hint={more.hint} className={more.long ? 'sm:col-span-2' : ''}>
      {key === 'notes'
        ? <textarea rows={3} maxLength={4000} value={form[key]} disabled={busy} onChange={(event) => setForm({ ...form, [key]: event.target.value })} className={inputClass} dir="auto" />
        : <input type={more.type ?? 'text'} maxLength={more.max ?? 255} value={form[key]} disabled={busy} onChange={(event) => setForm({ ...form, [key]: event.target.value })} className={inputClass} dir={more.ltr ? 'ltr' : 'auto'} />}
    </Field>
  )
  return (
    <Dialog wide busy={busy} onClose={onClose} title={company ? text('تعديل شركة الصيانة', 'Edit maintenance company') : text('إضافة شركة صيانة', 'Add maintenance company')} description={text('تُطبع هذه البيانات في بروتوكول الصيانة.', 'These details are printed in the maintenance protocol.')}>
      <form onSubmit={(event) => void submit(event)} noValidate className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
          {field('name_ar', text('الاسم بالعربية', 'Name in Arabic'), { required: true })}
          {field('name_en', text('الاسم بالإنجليزية', 'Name in English'), { ltr: true })}
          {field('contact_person', text('المسؤول عن التواصل', 'Contact person'))}
          {field('phone', text('الهاتف', 'Phone'), { ltr: true, max: 50, type: 'tel' })}
          {field('email', text('البريد الإلكتروني', 'Email'), { ltr: true, type: 'email' })}
          {field('specialities', text('التخصصات', 'Specialities'), { max: 500 })}
          {field('commercial_register', text('رقم السجل التجاري', 'Commercial register number'), { ltr: true, max: 50 })}
          {field('tax_number', text('الرقم الضريبي', 'Tax number'), { ltr: true, max: 50 })}
          {field('address', text('العنوان', 'Address'), { long: true, max: 500 })}
          {field('notes', text('ملاحظات', 'Notes'), { long: true })}
        </div>
        <ImagePicker label={text('شعار الشركة', 'Company logo')} hasCurrent={Boolean(saved?.logo_version)} change={logo} onChange={setLogo} disabled={busy}
          current={saved?.logo_version ? <CompanyLogo company={saved} size="h-full w-full border-0" /> : <span className="text-xs text-slate-500">{text('بدون شعار', 'No logo')}</span>} />
        {error && <Notice tone="error">{error}</Notice>}
        <DialogActions busy={busy} onCancel={onClose} submitLabel={company ? text('حفظ التغييرات', 'Save changes') : text('إضافة الشركة', 'Add company')} />
      </form>
    </Dialog>
  )
}
