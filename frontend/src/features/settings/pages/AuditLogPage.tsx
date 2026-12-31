import { useState } from 'react'
import { ScrollText } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import DataTable, { type Column } from '../../../components/ui/DataTable'
import LoadingState from '../../../components/ui/loading-state'
import { Card, Dialog, EmptyState, Notice, Pager } from '../../../components/ui/form'
import { filterClass, secondaryButton } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { apiErrorText } from '../../../locales/apiErrors'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { useLanguage } from '../../../locales/languageStore'
import { formatMoment } from '../../../utils/format'
import { canManageSystemSettings } from '../../adminPermissions'
import { useAuth } from '../../auth/context/AuthContext'
import { auditService, type AuditAction, type AuditEntry } from '../services/systemAdminService'

const PAGE_SIZE = 20
const TABLES: [string, string, string][] = [
  ['devices', 'الأجهزة', 'Devices'], ['maintenance_tickets', 'البلاغات', 'Tickets'], ['ticket_assignments', 'إسناد البلاغات', 'Ticket assignments'],
  ['maintenance_records', 'سجلات الصيانة', 'Maintenance records'], ['maintenance_schedules', 'جداول الصيانة', 'Maintenance schedules'],
  ['maintenance_parts', 'القطع المستخدمة', 'Parts used'], ['part_inventory', 'المخزون', 'Stock'], ['parts', 'قطع الغيار', 'Spare parts'],
  ['stock_counts', 'الجرد', 'Stock counts'], ['maintenance_contracts', 'عقود الصيانة', 'Contracts'], ['maintenance_companies', 'شركات الصيانة', 'Companies'],
  ['risk_assessments', 'تقييمات المخاطر', 'Risk assessments'], ['qa_records', 'سجلات الجودة', 'Quality records'], ['users', 'المستخدمون', 'Users'],
  ['attachments', 'المرفقات', 'Attachments'], ['departments', 'الأقسام', 'Departments'], ['locations', 'المواقع', 'Locations'],
  ['hospitals', 'المستشفيات', 'Hospitals'], ['organizations', 'المؤسسة', 'Organization'], ['imports', 'الاستيراد', 'Imports'],
]

const show = (value: unknown) => value === null || value === undefined ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value)

/** Read-only, administrators only. The backend never puts passwords or tokens in the audit log. */
export default function AuditLogPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const [table, setTable] = useState('')
  const [action, setAction] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<AuditEntry | null>(null)
  const allowed = canManageSystemSettings(user?.role)
  const { data, loading, error, reload } = useLoad(allowed ? `${table}|${action}|${page}` : null,
    () => auditService.list({ table_name: table, action, page, page_size: PAGE_SIZE }))
  if (!allowed) return <main dir={getLanguageDirection(language)} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">{text('سجل التدقيق متاح لمسؤول النظام فقط.', 'The audit log is available to administrators only.')}</main>

  const tableName = (name: string) => { const known = TABLES.find(([id]) => id === name); return known ? text(known[1], known[2]) : name }
  const actionName = (value: AuditAction) => ({ insert: text('إضافة', 'Added'), update: text('تعديل', 'Changed'), delete: text('حذف', 'Deleted') })[value]
  const actor = (row: AuditEntry) => row.user_name ?? text('النظام', 'System')
  const fields = (row: AuditEntry) => [...new Set([...Object.keys(row.old_values ?? {}), ...Object.keys(row.new_values ?? {})])]
  const columns: Column<AuditEntry>[] = [
    { key: 'when', heading: true, label: text('الوقت', 'Time'), render: (row) => formatMoment(row.created_at, language) },
    { key: 'who', label: text('المستخدم', 'User'), render: (row) => <bdi>{actor(row)}</bdi> },
    { key: 'action', label: text('العملية', 'Action'), render: (row) => <span className={`rounded-full px-2.5 py-1 text-xs font-bold ${{ insert: 'bg-emerald-100 text-emerald-800', update: 'bg-sky-100 text-sky-900', delete: 'bg-rose-100 text-rose-800' }[row.action]}`}>{actionName(row.action)}</span> },
    { key: 'table', label: text('البيانات', 'Data'), render: (row) => tableName(row.table_name) },
    { key: 'details', end: true, label: text('التفاصيل', 'Details'), render: (row) => <button type="button" className={secondaryButton} onClick={() => setOpen(row)}>{text('عرض', 'View')}</button> },
  ]
  return (
    <main dir={getLanguageDirection(language)} className="mx-auto min-h-full w-full max-w-[1400px] space-y-5 pb-24 text-slate-800">
      <PageHeader section={text('إدارة النظام', 'System')} current={text('سجل التدقيق', 'Audit log')} title={text('سجل التدقيق', 'Audit log')}
        description={text('من غيّر ماذا ومتى. للقراءة فقط.', 'Who changed what, and when. Read-only.')} />
      <Card>
        <div className="grid gap-3 border-b border-slate-100 p-4 sm:grid-cols-2">
          <select aria-label={text('البيانات', 'Data')} value={table} onChange={(event) => { setTable(event.target.value); setPage(1) }} className={filterClass}><option value="">{text('كل البيانات', 'All data')}</option>{TABLES.map(([id, ar, en]) => <option key={id} value={id}>{text(ar, en)}</option>)}</select>
          <select aria-label={text('العملية', 'Action')} value={action} onChange={(event) => { setAction(event.target.value); setPage(1) }} className={filterClass}><option value="">{text('كل العمليات', 'All actions')}</option>{(['insert', 'update', 'delete'] as const).map((id) => <option key={id} value={id}>{actionName(id)}</option>)}</select>
        </div>
        {loading && !data ? <LoadingState label={text('جارٍ تحميل السجل...', 'Loading the audit log...')} count={5} />
          : error ? <div className="p-5"><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice></div>
          : !data?.total ? <EmptyState icon={<ScrollText size={20} />} title={text('لا توجد عمليات مطابقة', 'No matching entries')} />
          : <><DataTable label={text('سجل التدقيق', 'Audit log')} columns={columns} rows={data.items} rowKey={(row) => row.id} /><div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} /></div></>}
      </Card>
      {open && (
        <Dialog wide title={`${actionName(open.action)}: ${tableName(open.table_name)}`} description={`${actor(open)} · ${formatMoment(open.created_at, language)}`} onClose={() => setOpen(null)}>
          <DataTable label={text('القيم', 'Values')} rows={fields(open).map((name) => ({ name }))} rowKey={(row) => row.name} columns={[
            { key: 'name', heading: true, label: text('الحقل', 'Field'), render: (row) => <bdi className="font-mono text-xs">{row.name}</bdi> },
            { key: 'old', label: text('قبل', 'Before'), render: (row) => <bdi className="break-all">{show(open.old_values?.[row.name])}</bdi> },
            { key: 'new', label: text('بعد', 'After'), render: (row) => <bdi className="break-all">{show(open.new_values?.[row.name])}</bdi> },
          ]} />
        </Dialog>
      )}
    </main>
  )
}
