import LoadingState from '../../../components/ui/loading-state'
import { useCallback, useEffect, useState } from 'react'
import { ArrowDownUp, BriefcaseBusiness, Plus, RotateCw, Search, UserRoundCog, UsersRound } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import UserFormDialog from '../../users/components/UserFormDialog'
import type { CreateUserInput } from '../../users/types'
import { usersService } from '../../users/services/usersService'
import { referenceService, type HospitalOption } from '../../../services/reference.service'
import { staffService } from '../services/staffService'
import type { AssignableRole, StaffMember, StaffResponse } from '../types'
import { canManageTechnicians } from '../../adminPermissions'

const PAGE_SIZE = 10

export default function TechniciansPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const allowed = canManageTechnicians(user?.role)
  const [data, setData] = useState<StaffResponse>({ items: [], total: 0, page: 1, page_size: PAGE_SIZE, summary: { total_staff: 0, technicians: 0, open_assignments: 0 } })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const [query, setQuery] = useState('')
  const [role, setRole] = useState<'' | AssignableRole>('')
  const [hospitalId, setHospitalId] = useState('')
  const [hospitals, setHospitals] = useState<HospitalOption[]>([])
  const [page, setPage] = useState(1)
  const [sort, setSort] = useState<'name' | 'workload'>('name')
  const [selected, setSelected] = useState<StaffMember | null>(null)
  const [adding, setAdding] = useState(false)
  const [saving, setSaving] = useState(false)

  const effectiveHospitalId = user?.role === 'biomedical_engineer' ? user.hospital_id : hospitalId.trim() || undefined
  const load = useCallback(async () => {
    if (!allowed) return
    setError('')
    try {
      const result = await staffService.list({ page, page_size: PAGE_SIZE, hospital_id: effectiveHospitalId, role: role || undefined, q: query.trim() || undefined, sort, language })
      setData(result)
    } catch {
      setError(text('تعذر تحميل الكادر. أعد المحاولة.', 'Could not load staff. Please retry.'))
    } finally { setLoading(false) }
  }, [allowed, page, effectiveHospitalId, role, query, sort, language, text])
  useEffect(() => { if (allowed) void Promise.resolve().then(load) }, [allowed, load])

  const isAdmin = user?.role === 'admin'
  useEffect(() => {
    if (!isAdmin) return
    let active = true
    referenceService.hospitals().then((list) => { if (active) setHospitals(list) }).catch(() => undefined) // the filter stays empty
    return () => { active = false }
  }, [isAdmin])

  const items = data.items
  const pageCount = Math.max(1, Math.ceil(data.total / PAGE_SIZE))
  const roleLabel = (value: AssignableRole) => value === 'technician' ? text('فني أجهزة طبية', 'Technician') : text('مهندس أجهزة طبية', 'Biomedical engineer')

  async function addStaff(input: CreateUserInput) {
    setSaving(true)
    try {
      await usersService.create(input)
      setAdding(false)
      setFeedback(text('تمت إضافة الفني.', 'Technician added.'))
      setLoading(true)
      await load()
    } finally { setSaving(false) }
  }

  if (!allowed) return <main dir={direction} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">{text('تتطلب هذه الصفحة صلاحية مسؤول النظام أو مهندس الأجهزة الطبية.', 'This page requires administrator or biomedical engineer access.')}</main>

  return <main dir={direction} className="mx-auto flex min-h-full w-full max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')} current={text('الفنيون', 'Technicians')} title={text('الفنيون والمهندسون', 'Technicians and engineers')} description={text('استعراض الكادر النشط القابل للإسناد وعبء البلاغات المفتوحة.', 'Browse active assignable staff and their open ticket workload.')} actions={user?.role === 'admin' ? <button type="button" onClick={() => setAdding(true)} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560]"><Plus size={18} />{text('إضافة فني', 'Add technician')}</button> : undefined} />
    {feedback && <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800">{feedback}</p>}
    {error && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}<button type="button" onClick={() => { setLoading(true); void load() }} className="inline-flex items-center gap-1 font-bold"><RotateCw size={16} />{text('إعادة المحاولة', 'Retry')}</button></div>}
    <section className="grid gap-3 sm:grid-cols-3">{[
      { icon: UsersRound, label: text('إجمالي الكادر', 'Total staff'), value: data.summary.total_staff },
      { icon: UserRoundCog, label: text('\u0641\u0646\u064a\u0648\u0646', 'Technicians'), value: data.summary.technicians },
      { icon: BriefcaseBusiness, label: text('\u0628\u0644\u0627\u063a\u0627\u062a \u0645\u0641\u062a\u0648\u062d\u0629', 'Open assignments'), value: data.summary.open_assignments },
    ].map(({ icon: Icon, label, value }) => <article key={label} className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"><span className="grid h-10 w-10 place-items-center rounded-lg bg-[#e8f8f6] text-[#0e7560]"><Icon size={18} /></span><div><p className="text-xs font-semibold text-slate-500">{label}</p><p className="mt-1 text-2xl font-extrabold text-[#173b50]">{value}</p></div></article>)}</section>
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="relative block"><span className="sr-only">{text('البحث في الكادر', 'Search staff')}</span><Search size={16} className={`pointer-events-none absolute ${direction === 'rtl' ? 'right-3' : 'left-3'} top-3 text-slate-400`} /><input value={query} onChange={(event) => { setLoading(true); setQuery(event.target.value); setPage(1) }} placeholder={text('الاسم أو البريد الإلكتروني', 'Name or email')} className={`min-h-10 w-full rounded-lg border border-slate-200 px-3 text-sm ${direction === 'rtl' ? 'pr-9' : 'pl-9'}`} /></label>
        <select aria-label={text('تصفية حسب الدور', 'Filter by role')} value={role} onChange={(event) => { setLoading(true); setRole(event.target.value as '' | AssignableRole); setPage(1) }} className="min-h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm"><option value="">{text('كل الأدوار', 'All roles')}</option><option value="technician">{roleLabel('technician')}</option><option value="biomedical_engineer">{roleLabel('biomedical_engineer')}</option></select>
        {isAdmin && <select aria-label={text('تصفية حسب المستشفى', 'Filter by hospital')} value={hospitalId} onChange={(event) => { setLoading(true); setHospitalId(event.target.value); setPage(1) }} className="min-h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm"><option value="">{text('كل المستشفيات', 'All hospitals')}</option>{hospitals.map((hospital) => <option key={hospital.id} value={hospital.id}>{hospital.name}</option>)}</select>}
        <button type="button" onClick={() => { setLoading(true); setSort((value) => value === 'name' ? 'workload' : 'name') }} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-sm font-bold text-slate-700"><ArrowDownUp size={16} />{sort === 'name' ? text('ترتيب حسب الاسم', 'Sort by name') : text('ترتيب حسب عبء العمل', 'Sort by workload')}</button>
      </div>
      <div className="mt-4 overflow-x-auto rounded-lg border border-slate-200"><table className="w-full min-w-[760px] text-start text-sm"><thead className="bg-slate-50 text-xs text-slate-500"><tr>{[text('الفني', 'Staff member'), text('الدور', 'Role'), text('المستشفى', 'Hospital'), text('القسم', 'Department'), text('الإسنادات المفتوحة', 'Open assignments'), text('التفاصيل', 'Details')].map((heading) => <th key={heading} className="px-4 py-3 font-bold">{heading}</th>)}</tr></thead><tbody className="divide-y divide-slate-100">{!loading && items.map((item) => <tr key={item.id}><td className="px-4 py-3"><strong className="block text-[#173b50]">{item.full_name}</strong><span dir="ltr" className="text-xs text-slate-500">{item.email}</span></td><td className="px-4 py-3">{roleLabel(item.role)}</td><td className="px-4 py-3">{item.hospital_name}</td><td className="px-4 py-3">{item.department_name || text('غير محدد', 'Not set')}</td><td className="px-4 py-3"><span className={`rounded-full px-2.5 py-1 text-xs font-bold ${item.open_assignments > 5 ? 'bg-amber-50 text-amber-800' : 'bg-emerald-50 text-emerald-800'}`}>{item.open_assignments}</span></td><td className="px-4 py-3"><button type="button" onClick={() => setSelected(item)} className="text-xs font-bold text-teal-700">{text('عرض التفاصيل', 'View details')}</button></td></tr>)}</tbody></table>{loading ? <LoadingState label={text('جارٍ تحميل الكادر...', 'Loading staff...')} /> : !items.length ? <p className="p-8 text-center text-sm text-slate-500">{text('لا يوجد كادر مطابق.', 'No matching staff found.')}</p> : null}</div>
      <footer className="mt-4 flex items-center justify-between gap-3 text-xs text-slate-500"><span>{text('عدد النتائج', 'Results')}: {data.total}</span><div className="flex items-center gap-2"><button type="button" disabled={page <= 1} onClick={() => { setLoading(true); setPage((value) => value - 1) }} className="min-h-9 rounded-md border border-slate-200 px-3 disabled:opacity-70">{text('السابق', 'Previous')}</button><span>{page} / {pageCount}</span><button type="button" disabled={page >= pageCount} onClick={() => { setLoading(true); setPage((value) => value + 1) }} className="min-h-9 rounded-md border border-slate-200 px-3 disabled:opacity-70">{text('التالي', 'Next')}</button></div></footer>
    </section>
    {selected && <div className="fixed inset-0 z-[140] grid place-items-center bg-slate-950/40 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelected(null) }}><section role="dialog" aria-modal="true" dir={direction} className="w-full max-w-md rounded-2xl bg-white p-5 shadow-xl"><h2 className="text-lg font-extrabold text-[#173b50]">{text('بيانات الكادر', 'Staff details')}</h2><dl className="mt-4 grid gap-3 text-sm"><div><dt className="text-xs text-slate-500">{text('الاسم', 'Name')}</dt><dd className="font-bold">{selected.full_name}</dd></div><div><dt className="text-xs text-slate-500">{text('البريد الإلكتروني', 'Email')}</dt><dd dir="ltr" className="text-start">{selected.email}</dd></div><div><dt className="text-xs text-slate-500">{text('الدور', 'Role')}</dt><dd>{roleLabel(selected.role)}</dd></div><div><dt className="text-xs text-slate-500">{text('المستشفى', 'Hospital')}</dt><dd>{selected.hospital_name}</dd></div><div><dt className="text-xs text-slate-500">{text('القسم', 'Department')}</dt><dd>{selected.department_name || text('غير محدد', 'Not set')}</dd></div><div><dt className="text-xs text-slate-500">{text('الإسنادات المفتوحة', 'Open assignments')}</dt><dd>{selected.open_assignments}</dd></div></dl><button type="button" onClick={() => setSelected(null)} className="mt-5 min-h-10 rounded-lg border border-slate-200 px-4 text-sm font-bold">{text('إغلاق', 'Close')}</button></section></div>}
    {adding && <UserFormDialog initialRole="technician" initialHospitalId={user?.role === 'biomedical_engineer' ? user.hospital_id : ''} busy={saving} onClose={() => setAdding(false)} onCreate={addStaff} onUpdate={async () => undefined} />}
  </main>
}
