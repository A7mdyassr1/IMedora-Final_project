import { useState } from 'react'
import { ClipboardList } from 'lucide-react'
import { Link } from 'react-router-dom'

import LoadingState from '../../../components/ui/loading-state'
import DataTable, { type Column } from '../../../components/ui/DataTable'
import { EmptyState, Notice, Pager } from '../../../components/ui/form'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { displayDeviceName, displayMaintenanceType } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { companyService } from '../../../services/contract.service'
import type { MaintenanceRecordResponse } from '../../../types/maintenance.types'
import { formatDay } from '../../../utils/format'

/** Work recorded for a company, or under one contract: the ordinary maintenance records. */
export default function VisitsList({ companyId, contractId }: { companyId?: string; contractId?: string }) {
  const { language, text } = useLanguage()
  const [page, setPage] = useState(1)
  const { data, loading, error } = useLoad(`${companyId}|${contractId}|${page}`, () => companyService.visits({ company_id: companyId, contract_id: contractId, page, page_size: 10 }), ['maintenance'])
  const columns: Column<MaintenanceRecordResponse>[] = [
    { key: 'device', heading: true, label: text('الجهاز', 'Device'), render: (r) => <Link to={`/devices/${r.device.id}`} className="font-semibold text-teal-800 hover:underline">{displayDeviceName(r.device.name, language)} <span dir="ltr" className="text-xs font-normal text-slate-500">{r.device.device_code}</span></Link> },
    { key: 'date', label: text('التاريخ', 'Date'), render: (r) => <span className="whitespace-nowrap">{formatDay(r.performed_at, language)}</span> },
    { key: 'type', label: text('نوع الصيانة', 'Type'), render: (r) => displayMaintenanceType(r.maintenance_type.name, language) },
    { key: 'technician', label: text('فني الشركة', 'Company technician'), render: (r) => r.external_technician ?? '—' },
    { key: 'work', label: text('العمل المنفذ', 'Work'), render: (r) => <span className="line-clamp-2 max-w-md" dir="auto">{r.description}</span> },
  ]
  if (loading && !data) return <LoadingState label={text('جارٍ تحميل الزيارات...', 'Loading visits...')} count={3} />
  if (error) return <div className="p-5"><Notice tone="error">{apiErrorText(error, language)}</Notice></div>
  if (!data?.total) return <EmptyState icon={<ClipboardList size={20} />} title={text('لا توجد زيارات مسجلة', 'No visits recorded')} hint={text('سجّل الزيارة من «سجلات الصيانة» واختر شركة الصيانة.', 'Record a visit in “Maintenance records” and choose the maintenance company.')} />
  return <><DataTable label={text('زيارات الشركة', 'Company visits')} columns={columns} rows={data.items} rowKey={(r) => r.id} /><div className="border-t border-slate-100 p-4"><Pager page={page} pageSize={10} total={data.total} onChange={setPage} /></div></>
}
