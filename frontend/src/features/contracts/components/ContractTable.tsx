import { Link } from 'react-router-dom'

import DataTable, { type Column } from '../../../components/ui/DataTable'
import { useLanguage } from '../../../locales/languageStore'
import { displayHospitalName } from '../../../locales/displayLabels'
import type { MaintenanceContract } from '../../../types/contract.types'
import { formatDay, formatMoney, formatNumber } from '../../../utils/format'
import { useAuth } from '../../auth/context/AuthContext'
import { typeText } from '../labels'
import { CompanyLabel, DaysRemaining, StatusBadge } from './bits'

export default function ContractTable({ contracts, hideCompany = false }: { contracts: MaintenanceContract[]; hideCompany?: boolean }) {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const prices = contracts.some((contract) => !contract.commercial_hidden)
  const columns: (Column<MaintenanceContract> | false)[] = [
    { key: 'title', heading: true, label: text('العقد', 'Contract'), render: (c) => <Link to={`/maintenance/contracts/${c.id}`} className="block min-w-0 font-bold text-teal-800 hover:underline"><span dir="auto">{c.title}</span><span className="mt-0.5 block text-xs font-normal text-slate-500"><span dir="ltr">{c.contract_number}</span> · {typeText(c.contract_type, language)}</span></Link> },
    !hideCompany && { key: 'company', label: text('الشركة', 'Company'), render: (c) => <CompanyLabel company={c.company} /> },
    user?.role === 'admin' && { key: 'hospital', label: text('المستشفى', 'Hospital'), render: (c) => displayHospitalName(c.hospital.name, language) },
    { key: 'status', label: text('الحالة', 'Status'), render: (c) => <StatusBadge status={c.status} /> },
    { key: 'end', label: text('ينتهي في', 'Ends on'), render: (c) => <span className="whitespace-nowrap">{formatDay(c.end_date, language)}</span> },
    { key: 'days', label: text('المتبقي', 'Remaining'), render: (c) => <span className="whitespace-nowrap"><DaysRemaining days={c.days_remaining} /></span> },
    { key: 'devices', label: text('الأجهزة', 'Devices'), render: (c) => formatNumber(c.device_count, language) },
    prices && { key: 'value', end: true, label: text('القيمة', 'Value'), render: (c) => <span className="whitespace-nowrap">{formatMoney(c.value, c.currency, language)}</span> },
  ]
  return <DataTable label={text('العقود', 'Contracts')} columns={columns.filter((c) => c !== false)} rows={contracts} rowKey={(c) => c.id} />
}
