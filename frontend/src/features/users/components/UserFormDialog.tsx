import { useEffect, useState, type FormEvent } from 'react'
import { X } from 'lucide-react'
import { apiErrorText } from '../../../locales/apiErrors'
import { useLanguage } from '../../../locales/languageStore'
import { ApiError } from '../../../services/apiClient'
import { referenceService, type DepartmentOption, type HospitalOption } from '../../../services/reference.service'
import type { UserRole } from '../../../types/auth.types'
import type { CreateUserInput, ManagedUser, UpdateUserInput } from '../types'

const roles: UserRole[] = ['admin', 'biomedical_engineer', 'technician', 'department_user']

interface Props {
  user?: ManagedUser
  initialRole?: UserRole
  initialHospitalId?: string
  busy: boolean
  onClose: () => void
  onCreate: (input: CreateUserInput) => Promise<void>
  onUpdate: (id: string, input: UpdateUserInput) => Promise<void>
}

export default function UserFormDialog({ user, initialRole = 'technician', initialHospitalId = '', busy, onClose, onCreate, onUpdate }: Props) {
  const { language, text } = useLanguage()
  const [fullName, setFullName] = useState(user?.full_name ?? '')
  const [email, setEmail] = useState(user?.email ?? '')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<UserRole>(user?.role ?? initialRole)
  const [hospitalId, setHospitalId] = useState(user?.hospital_id ?? initialHospitalId)
  const [departmentId, setDepartmentId] = useState(user?.department_id ?? '')
  const [error, setError] = useState('')
  const [hospitals, setHospitals] = useState<HospitalOption[]>([])
  const [departments, setDepartments] = useState<DepartmentOption[]>([])

  useEffect(() => {
    let active = true
    Promise.all([referenceService.hospitals(), referenceService.departments()])
      .then(([hospitalList, departmentList]) => { if (active) { setHospitals(hospitalList); setDepartments(departmentList) } })
      .catch(() => { if (active) setError(text('تعذر تحميل المستشفيات والأقسام.', 'Could not load hospitals and departments.')) })
    return () => { active = false }
  }, [text])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) { if (event.key === 'Escape' && !busy) onClose() }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [busy, onClose])

  const roleLabel = (value: UserRole) => ({
    admin: text('مسؤول النظام', 'Administrator'),
    biomedical_engineer: text('مهندس الأجهزة الطبية', 'Biomedical engineer'),
    technician: text('فني الأجهزة الطبية', 'Technician'),
    department_user: text('مستخدم القسم', 'Department user'),
  })[value]

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    if (!fullName.trim() || !email.trim() || !hospitalId.trim()) {
      setError(text('أدخل الاسم والبريد الإلكتروني والمستشفى.', 'Enter a name, email, and hospital.'))
      return
    }
    if (!user && (password.length < 10 || password.length > 128)) {
      setError(text('يجب أن تكون كلمة المرور بين 10 و128 حرفًا.', 'Password must be between 10 and 128 characters.'))
      return
    }
    try {
      if (user) {
        await onUpdate(user.id, { full_name: fullName.trim(), email: email.trim(), role, hospital_id: hospitalId.trim(), department_id: departmentId.trim() || null })
      } else {
        await onCreate({ full_name: fullName.trim(), email: email.trim(), password, role, hospital_id: hospitalId.trim(), department_id: departmentId.trim() || null })
      }
    } catch (reason) {
      setError(reason instanceof ApiError ? apiErrorText(reason, language) : reason instanceof Error ? reason.message : text('تعذر حفظ المستخدم.', 'Could not save the user.'))
    }
  }

  const inputClass = 'mt-1 block min-h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10'
  return <div className="fixed inset-0 z-[150] flex items-center justify-center bg-slate-950/40 p-3 sm:p-5" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
    <section role="dialog" aria-modal="true" aria-labelledby="user-form-title" dir={language === 'ar' ? 'rtl' : 'ltr'} className="max-h-[92dvh] w-full max-w-xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-xl sm:p-6">
      <header className="mb-5 flex items-start justify-between gap-4">
        <div><h2 id="user-form-title" className="text-lg font-extrabold text-[#173b50]">{user ? text('تعديل المستخدم', 'Edit user') : text('إضافة مستخدم', 'Add user')}</h2><p className="mt-1 text-sm text-slate-500">{text('أدخل بيانات الحساب وصلاحياته.', 'Enter account details and permissions.')}</p></div>
        <button type="button" onClick={onClose} disabled={busy} aria-label={text('إغلاق', 'Close')} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><X size={18} /></button>
      </header>
      <form className="space-y-3.5" onSubmit={(event) => void submit(event)}>
        <label className="block text-xs font-bold text-slate-600">{text('الاسم الكامل', 'Full name')}<input autoComplete="name" required value={fullName} onChange={(event) => setFullName(event.target.value)} className={inputClass} /></label>
        <label className="block text-xs font-bold text-slate-600">{text('البريد الإلكتروني', 'Email')}<input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} className={inputClass} dir="ltr" /></label>
        {!user && <label className="block text-xs font-bold text-slate-600">{text('كلمة المرور', 'Password')}<input type="password" autoComplete="new-password" minLength={10} maxLength={128} required value={password} onChange={(event) => setPassword(event.target.value)} className={inputClass} dir="ltr" /><span className="mt-1 block font-normal text-slate-400">{text('من 10 إلى 128 حرفًا.', '10 to 128 characters.')}</span></label>}
        <label className="block text-xs font-bold text-slate-600">{text('الدور', 'Role')}<select value={role} onChange={(event) => setRole(event.target.value as UserRole)} className={inputClass}>{roles.map((value) => <option key={value} value={value}>{roleLabel(value)}</option>)}</select></label>
        <label className="block text-xs font-bold text-slate-600">{text('المستشفى', 'Hospital')}<select required value={hospitalId} onChange={(event) => { setHospitalId(event.target.value); setDepartmentId('') }} className={inputClass}><option value="">{text('اختر المستشفى', 'Select a hospital')}</option>{hospitals.map((hospital) => <option key={hospital.id} value={hospital.id}>{hospital.name}</option>)}</select></label>
        <label className="block text-xs font-bold text-slate-600">{text('القسم (اختياري)', 'Department (optional)')}<select value={departmentId} onChange={(event) => setDepartmentId(event.target.value)} className={inputClass}><option value="">{text('بدون قسم', 'No department')}</option>{departments.filter((item) => item.hospital_id === hospitalId).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2 pt-2"><button type="button" onClick={onClose} disabled={busy} className="min-h-10 rounded-lg border border-slate-200 px-4 text-sm font-bold text-slate-600">{text('إلغاء', 'Cancel')}</button><button type="submit" disabled={busy} className="min-h-10 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560] disabled:opacity-70">{busy ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ', 'Save')}</button></div>
      </form>
    </section>
  </div>
}
