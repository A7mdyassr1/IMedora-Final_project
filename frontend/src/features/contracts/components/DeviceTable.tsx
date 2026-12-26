import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import DataTable, { type Column } from '../../../components/ui/DataTable'
import { useLanguage } from '../../../locales/languageStore'
import { displayDepartmentName, displayDeviceName, displayHospitalName } from '../../../locales/displayLabels'
import type { CoveredDevice } from '../../../types/contract.types'

type Row = Pick<CoveredDevice, 'id' | 'device_code' | 'name' | 'serial_number' | 'manufacturer_name' | 'model_name' | 'department_name' | 'hospital_name'>

export default function DeviceTable({ devices, showHospital, action }: { devices: Row[]; showHospital?: boolean; action?: (device: Row) => ReactNode }) {
  const { language, text } = useLanguage()
  const columns: (Column<Row> | false)[] = [
    { key: 'device', heading: true, label: text('الجهاز', 'Device'), render: (d) => <Link to={`/devices/${d.id}`} className="font-bold text-teal-800 hover:underline">{displayDeviceName(d.name, language)}</Link> },
    { key: 'code', label: text('الكود', 'Code'), render: (d) => <span dir="ltr">{d.device_code}</span> },
    { key: 'model', label: text('الشركة المصنعة والطراز', 'Manufacturer and model'), render: (d) => <span dir="auto">{d.manufacturer_name} · {d.model_name}</span> },
    { key: 'serial', label: text('الرقم التسلسلي', 'Serial number'), render: (d) => d.serial_number ? <span dir="ltr">{d.serial_number}</span> : '—' },
    { key: 'department', label: text('القسم', 'Department'), render: (d) => displayDepartmentName(d.department_name, language) },
    Boolean(showHospital) && { key: 'hospital', label: text('المستشفى', 'Hospital'), render: (d) => displayHospitalName(d.hospital_name, language) },
    action ? { key: 'action', end: true, label: text('إجراء', 'Action'), render: action } : false,
  ]
  return <DataTable label={text('الأجهزة المشمولة', 'Covered devices')} columns={columns.filter((c) => c !== false)} rows={devices} rowKey={(d) => d.id} />
}
