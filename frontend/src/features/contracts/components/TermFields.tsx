import { Field } from '../../../components/ui/form'
import { inputClass } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'
import { fieldText } from '../labels'
import type { TermForm } from '../terms'

export default function TermFields({ form, onChange, currency, disabled }: { form: TermForm; onChange: (form: TermForm) => void; currency: string; disabled?: boolean }) {
  const { language, text } = useLanguage()
  const number = (key: 'preventive_visits_per_year' | 'response_time_hours' | 'repair_time_hours' | 'renewal_notice_days') => (
    <Field label={fieldText(key, language)}><input inputMode="numeric" dir="ltr" value={form[key]} disabled={disabled} onChange={(event) => onChange({ ...form, [key]: event.target.value })} className={inputClass} /></Field>
  )
  const long = (key: 'payment_terms' | 'exclusions' | 'penalties', hint?: string) => (
    <Field label={fieldText(key, language)} hint={hint} className="sm:col-span-2"><textarea rows={2} maxLength={4000} dir="auto" value={form[key]} disabled={disabled} onChange={(event) => onChange({ ...form, [key]: event.target.value })} className={inputClass} /></Field>
  )
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={`${fieldText('value', language)} (${currency === 'EGP' ? text('جنيه مصري', 'EGP') : currency})`}><input inputMode="decimal" dir="ltr" value={form.value} disabled={disabled} onChange={(event) => onChange({ ...form, value: event.target.value })} className={inputClass} /></Field>
      {number('renewal_notice_days')}
      {long('payment_terms')}
      {number('preventive_visits_per_year')}{number('response_time_hours')}{number('repair_time_hours')}
      <label className="flex min-h-11 cursor-pointer items-center gap-3 self-end rounded-lg border border-slate-200 px-3 text-sm font-semibold text-slate-700"><input type="checkbox" checked={form.parts_included} disabled={disabled} onChange={(event) => onChange({ ...form, parts_included: event.target.checked })} className="h-4 w-4 accent-teal-700" />{fieldText('parts_included', language)}</label>
      {long('exclusions')}{long('penalties')}
    </div>
  )
}
