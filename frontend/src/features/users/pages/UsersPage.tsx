import LoadingState from '../../../components/ui/loading-state'
import { useCallback, useEffect, useState } from 'react'
import { Plus, RotateCw, Search, UserRound, UsersRound } from 'lucide-react'
import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { apiErrorText } from '../../../locales/apiErrors'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import ResetPasswordDialog from '../components/ResetPasswordDialog'
import UserFormDialog from '../components/UserFormDialog'
import { usersService } from '../services/usersService'
import type { CreateUserInput, ManagedUser, UpdateUserInput, UserListResult } from '../types'
import type { UserRole } from '../../../types/auth.types'
import { canManageUsers } from '../../adminPermissions'

const PAGE_SIZE = 10
const roleValues: UserRole[] = ['admin', 'biomedical_engineer', 'technician', 'department_user']
const emptyResult: UserListResult = {
  items: [], total: 0, summary: { total: 0, active: 0, inactive: 0 }, hospitals: [],
}

export default function UsersPage() {
  const { user: currentUser } = useAuth()
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const [data, setData] = useState<UserListResult>(emptyResult)
  const [loading, setLoading] = useState(true)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const [passwordFor, setPasswordFor] = useState<ManagedUser | null>(null)
  const [query, setQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState('all')
  const [hospitalFilter, setHospitalFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [page, setPage] = useState(1)
  const [dialog, setDialog] = useState<'create' | ManagedUser | null>(null)

  const load = useCallback(async () => {
    if (!canManageUsers(currentUser?.role)) return
    setError('')
    try {
      const result = await usersService.list({
        page,
        page_size: PAGE_SIZE,
        q: query,
        role: roleFilter === 'all' ? undefined : roleFilter as UserRole,
        hospital_id: hospitalFilter === 'all' ? undefined : hospitalFilter,
        status: statusFilter === 'all' ? undefined : statusFilter as 'active' | 'inactive',
        language,
      })
      setData(result)
    } catch {
      setError(text('تعذر تحميل بيانات المستخدمين. أعد المحاولة.', 'Could not load users. Please retry.'))
    } finally {
      setLoading(false)
    }
  }, [currentUser?.role, hospitalFilter, language, page, query, roleFilter, statusFilter, text])

  useEffect(() => { if (canManageUsers(currentUser?.role)) void Promise.resolve().then(load) }, [load, currentUser?.role])

  const roleLabel = (role: UserRole) => ({
    admin: text('\u0645\u0633\u0624\u0648\u0644 \u0627\u0644\u0646\u0638\u0627\u0645', 'Administrator'),
    biomedical_engineer: text('\u0645\u0647\u0646\u062f\u0633 \u0627\u0644\u0623\u062c\u0647\u0632\u0629 \u0627\u0644\u0637\u0628\u064a\u0629', 'Biomedical engineer'),
    technician: text('\u0641\u0646\u064a \u0627\u0644\u0623\u062c\u0647\u0632\u0629 \u0627\u0644\u0637\u0628\u064a\u0629', 'Technician'),
    department_user: text('\u0645\u0633\u062a\u062e\u062f\u0645 \u0627\u0644\u0642\u0633\u0645', 'Department user'),
  })[role]

  const pageCount = Math.max(1, Math.ceil(data.total / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount)

  async function createUser(input: CreateUserInput) {
    try {
      setBusyId('create')
      await usersService.create(input)
      setDialog(null)
      setFeedback(text('تمت إضافة المستخدم.', 'User added.'))
      setLoading(true)
      await load()
    } catch (reason) {
      if (reason instanceof Error) throw reason
      throw new Error(text('تعذر إضافة المستخدم.', 'Could not add the user.'))
    } finally { setBusyId(null) }
  }

  async function updateUser(id: string, input: UpdateUserInput) {
    if (id === currentUser?.id && currentUser.role === 'admin' && input.role && input.role !== 'admin') {
      throw new Error(text('\u0644\u0627 \u064a\u0645\u0643\u0646\u0643 \u0625\u0632\u0627\u0644\u0629 \u062f\u0648\u0631 \u0627\u0644\u0645\u0633\u0624\u0648\u0644 \u0639\u0646 \u062d\u0633\u0627\u0628\u0643 \u0627\u0644\u062d\u0627\u0644\u064a.', 'You cannot remove the administrator role from your current account.'))
    }
    try {
      setBusyId(id)
      await usersService.update(id, input)
      setDialog(null)
      setFeedback(text('تم تحديث بيانات المستخدم.', 'User updated.'))
      setLoading(true)
      await load()
    } catch (reason) {
      if (reason instanceof Error) throw reason
      throw new Error(text('تعذر تحديث المستخدم.', 'Could not update the user.'))
    } finally { setBusyId(null) }
  }

  async function resetPassword(id: string, password: string) {
    await usersService.resetPassword(id, password)
    setPasswordFor(null)
    setFeedback(text('تم تعيين كلمة المرور الجديدة.', 'The new password is set.'))
  }

  async function toggleActive(item: ManagedUser) {
    if (item.id === currentUser?.id && item.is_active) {
      setError(text('\u0644\u0627 \u064a\u0645\u0643\u0646\u0643 \u0625\u064a\u0642\u0627\u0641 \u062d\u0633\u0627\u0628 \u0627\u0644\u0645\u0633\u0624\u0648\u0644 \u0627\u0644\u0630\u064a \u062a\u0633\u062a\u062e\u062f\u0645\u0647 \u062d\u0627\u0644\u064a\u064b\u0627.', 'You cannot deactivate your current administrator account.'))
      return
    }
    setBusyId(item.id)
    setError('')
    try {
      await usersService.update(item.id, { is_active: !item.is_active })
      setFeedback(item.is_active
        ? text('تم إيقاف الحساب.', 'Account deactivated.')
        : text('تم تفعيل الحساب.', 'Account activated.'))
      setLoading(true)
      await load()
    } catch (reason) {
      setError(apiErrorText(reason, language))
    } finally { setBusyId(null) }
  }

  if (!canManageUsers(currentUser?.role)) return <main dir={direction} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">{text('\u062a\u062a\u0637\u0644\u0628 \u0625\u062f\u0627\u0631\u0629 \u0627\u0644\u0645\u0633\u062a\u062e\u062f\u0645\u064a\u0646 \u0635\u0644\u0627\u062d\u064a\u0629 \u0645\u0633\u0624\u0648\u0644 \u0627\u0644\u0646\u0638\u0627\u0645.', 'User management requires administrator access.')}</main>

  const selectClass = 'min-h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-[#149978]'
  return <main dir={direction} className="mx-auto flex min-h-full w-full max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader section={text('\u0625\u062f\u0627\u0631\u0629 \u0627\u0644\u0646\u0638\u0627\u0645', 'System')} current={text('\u0627\u0644\u0645\u0633\u062a\u062e\u062f\u0645\u0648\u0646 \u0648\u0627\u0644\u0635\u0644\u0627\u062d\u064a\u0627\u062a', 'Users and permissions')} title={text('\u0625\u062f\u0627\u0631\u0629 \u0627\u0644\u0645\u0633\u062a\u062e\u062f\u0645\u064a\u0646 \u0648\u0627\u0644\u0635\u0644\u0627\u062d\u064a\u0627\u062a', 'Users and permissions')} description={text('إدارة حسابات المستخدمين وأدوار الوصول.', 'Manage user accounts and access roles.')} actions={<button type="button" onClick={() => setDialog('create')} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560]"><Plus size={18} />{text('\u0625\u0636\u0627\u0641\u0629 \u0645\u0633\u062a\u062e\u062f\u0645', 'Add user')}</button>} />
    {feedback && <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800">{feedback}</p>}
    {error && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}<button type="button" onClick={() => { setLoading(true); void load() }} className="inline-flex items-center gap-1 font-bold"><RotateCw size={16} />{text('\u0625\u0639\u0627\u062f\u0629 \u0627\u0644\u0645\u062d\u0627\u0648\u0644\u0629', 'Retry')}</button></div>}
    <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      {[{ label: text('\u0625\u062c\u0645\u0627\u0644\u064a \u0627\u0644\u062d\u0633\u0627\u0628\u0627\u062a', 'Total users'), value: data.summary.total, icon: UsersRound }, { label: text('\u062d\u0633\u0627\u0628\u0627\u062a \u0646\u0634\u0637\u0629', 'Active users'), value: data.summary.active, icon: UserRound }, { label: text('\u062d\u0633\u0627\u0628\u0627\u062a \u0645\u062a\u0648\u0642\u0641\u0629', 'Inactive users'), value: data.summary.inactive, icon: UserRound }].map(({ label, value, icon: Icon }) => <article key={label} className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"><span className="grid h-10 w-10 place-items-center rounded-lg bg-[#e8f8f6] text-[#0e7560]"><Icon size={18} /></span><div><p className="text-xs font-semibold text-slate-500">{label}</p><p className="mt-1 text-2xl font-extrabold text-[#173b50]">{loading ? '—' : value}</p></div></article>)}</section>
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="relative block"><span className="sr-only">{text('\u0627\u0644\u0628\u062d\u062b \u0639\u0646 \u0645\u0633\u062a\u062e\u062f\u0645', 'Search users')}</span><Search size={16} className={`pointer-events-none absolute ${direction === 'rtl' ? 'right-3' : 'left-3'} top-3 text-slate-400`} /><input value={query} onChange={(event) => { setLoading(true); setQuery(event.target.value); setPage(1) }} placeholder={text('\u0627\u0644\u0627\u0633\u0645 \u0623\u0648 \u0627\u0644\u0628\u0631\u064a\u062f \u0627\u0644\u0625\u0644\u0643\u062a\u0631\u0648\u0646\u064a', 'Name or email')} className={`${selectClass} w-full ${direction === 'rtl' ? 'pr-9' : 'pl-9'}`} /></label>
        <select aria-label={text('\u062a\u0635\u0641\u064a\u0629 \u062d\u0633\u0628 \u0627\u0644\u062f\u0648\u0631', 'Filter by role')} value={roleFilter} onChange={(event) => { setLoading(true); setRoleFilter(event.target.value); setPage(1) }} className={selectClass}><option value="all">{text('\u0643\u0644 \u0627\u0644\u0623\u062f\u0648\u0627\u0631', 'All roles')}</option>{roleValues.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}</select>
        <select aria-label={text('\u062a\u0635\u0641\u064a\u0629 \u062d\u0633\u0628 \u0627\u0644\u0645\u0633\u062a\u0634\u0641\u0649', 'Filter by hospital')} value={hospitalFilter} onChange={(event) => { setLoading(true); setHospitalFilter(event.target.value); setPage(1) }} className={selectClass}><option value="all">{text('\u0643\u0644 \u0627\u0644\u0645\u0633\u062a\u0634\u0641\u064a\u0627\u062a', 'All hospitals')}</option>{data.hospitals.map((hospital) => <option key={hospital.id} value={hospital.id}>{hospital.name}</option>)}</select>
        <select aria-label={text('\u062a\u0635\u0641\u064a\u0629 \u062d\u0633\u0628 \u0627\u0644\u062d\u0627\u0644\u0629', 'Filter by status')} value={statusFilter} onChange={(event) => { setLoading(true); setStatusFilter(event.target.value); setPage(1) }} className={selectClass}><option value="all">{text('\u0643\u0644 \u0627\u0644\u062d\u0627\u0644\u0627\u062a', 'All statuses')}</option><option value="active">{text('\u0646\u0634\u0637', 'Active')}</option><option value="inactive">{text('\u0645\u062a\u0648\u0642\u0641', 'Inactive')}</option></select>
      </div>
      <div className="mt-4 overflow-hidden rounded-lg border border-slate-200">
        <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-start text-sm"><thead className="bg-slate-50 text-xs text-slate-500"><tr>{[text('\u0627\u0644\u0645\u0633\u062a\u062e\u062f\u0645', 'User'), text('\u0627\u0644\u062f\u0648\u0631', 'Role'), text('\u0627\u0644\u0645\u0633\u062a\u0634\u0641\u0649', 'Hospital'), text('\u0627\u0644\u0642\u0633\u0645', 'Department'), text('\u0627\u0644\u062d\u0627\u0644\u0629', 'Status'), text('\u062a\u0627\u0631\u064a\u062e \u0627\u0644\u0625\u0646\u0634\u0627\u0621', 'Created'), text('\u0627\u0644\u0625\u062c\u0631\u0627\u0621\u0627\u062a', 'Actions')].map((label) => <th key={label} scope="col" className="px-4 py-3 font-bold">{label}</th>)}</tr></thead><tbody className="divide-y divide-slate-100">{!loading && data.items.map((item) => <tr key={item.id} className="align-middle"><td className="px-4 py-3"><strong className="block text-[#173b50]">{item.full_name}</strong><span dir="ltr" className="mt-0.5 block text-xs text-slate-500">{item.email}</span></td><td className="px-4 py-3">{roleLabel(item.role)}</td><td className="px-4 py-3">{item.hospital_name}</td><td className="px-4 py-3">{item.department_name ?? text('\u0628\u062f\u0648\u0646 \u0642\u0633\u0645', 'Not set')}</td><td className="px-4 py-3"><span className={`rounded-full px-2.5 py-1 text-xs font-bold ${item.is_active ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-100 text-slate-600'}`}>{item.is_active ? text('\u0646\u0634\u0637', 'Active') : text('\u0645\u062a\u0648\u0642\u0641', 'Inactive')}</span></td><td className="px-4 py-3 text-xs text-slate-500">{item.created_at ? new Intl.DateTimeFormat(getLanguageLocale(language), { dateStyle: 'medium' }).format(new Date(item.created_at)) : text('\u063a\u064a\u0631 \u0645\u0633\u062c\u0644', 'Not recorded')}</td><td className="px-4 py-3"><div className="flex flex-wrap gap-2"><button type="button" disabled={busyId === item.id} onClick={() => setDialog(item)} className="text-xs font-bold text-teal-700">{text('\u062a\u0639\u062f\u064a\u0644', 'Edit')}</button>{item.id !== currentUser?.id && <button type="button" onClick={() => setPasswordFor(item)} className="text-xs font-bold text-teal-700">{text('كلمة مرور جديدة', 'New password')}</button>}<button type="button" disabled={busyId === item.id || item.id === currentUser?.id} onClick={() => void toggleActive(item)} className="text-xs font-bold text-amber-700">{item.is_active ? text('\u0625\u064a\u0642\u0627\u0641', 'Deactivate') : text('\u062a\u0641\u0639\u064a\u0644', 'Activate')}</button></div></td></tr>)}</tbody></table></div>
        {loading ? <LoadingState label={text('\u062c\u0627\u0631\u064d \u062a\u062d\u0645\u064a\u0644 \u0627\u0644\u0645\u0633\u062a\u062e\u062f\u0645\u064a\u0646...', 'Loading users...')} /> : data.items.length === 0 ? <p className="p-8 text-center text-sm text-slate-500">{text('\u0644\u0627 \u062a\u0648\u062c\u062f \u062d\u0633\u0627\u0628\u0627\u062a \u0645\u0637\u0627\u0628\u0642\u0629.', 'No matching user accounts.')}</p> : null}
      </div>
      <footer className="mt-4 flex items-center justify-between gap-3 text-xs text-slate-500"><span>{text('\u0627\u0644\u0646\u062a\u0627\u0626\u062c', 'Results')}: {data.total}</span><div className="flex items-center gap-2"><button type="button" disabled={currentPage <= 1} onClick={() => setPage((value) => value - 1)} className="min-h-9 rounded-md border border-slate-200 px-3 disabled:opacity-70">{text('\u0627\u0644\u0633\u0627\u0628\u0642', 'Previous')}</button><span>{currentPage} / {pageCount}</span><button type="button" disabled={currentPage >= pageCount} onClick={() => setPage((value) => value + 1)} className="min-h-9 rounded-md border border-slate-200 px-3 disabled:opacity-70">{text('\u0627\u0644\u062a\u0627\u0644\u064a', 'Next')}</button></div></footer>
    </section>
    {passwordFor && <ResetPasswordDialog user={passwordFor} onClose={() => setPasswordFor(null)} onReset={resetPassword} />}
    {dialog && <UserFormDialog user={dialog === 'create' ? undefined : dialog} busy={busyId !== null} onClose={() => setDialog(null)} onCreate={createUser} onUpdate={updateUser} />}
  </main>
}
