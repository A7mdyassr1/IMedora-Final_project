import type { UserRole } from './auth.types'
import type { DeviceStatus, RiskLevel } from './device.types'
import type { QARecordType, QAStatus } from './qualityAssurance.types'
import type { TicketStatus } from './ticket.types'
import type { Language } from '../locales/translations'

export type AnalyticsDatePreset = 'all' | 'last_7_days' | 'last_30_days' | 'last_90_days' | 'custom'

export interface AnalyticsFilters {
  date_preset: AnalyticsDatePreset
  date_from?: string
  date_to?: string
  department_id?: string
}

/** The signed-in user, for showing or hiding actions. The backend takes identity and scope from the token. */
export interface AnalyticsCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  hospital_name: string
  department_id: string | null
  role: UserRole
}

export interface AnalyticsDepartmentOption {
  id: string
  name: string
}

export interface AnalyticsKpis {
  total_devices: number
  active_devices: number
  under_maintenance_devices: number
  out_of_service_devices: number
  total_tickets: number
  open_tickets: number
  closed_tickets: number
  resolved_tickets: number
  overdue_maintenance: number
  maintenance_records: number
  inventory_items_total: number
  inventory_low_stock: number
  inventory_out_of_stock: number
  risk_assessments: number
  critical_risk_devices: number
  qa_records: number
  qa_pass_count: number
  qa_fail_count: number
}

export interface AnalyticsChartDatum {
  key: string
  label: string
  value: number
  color?: string
  secondary_label?: string
}

export interface AnalyticsTrendPoint {
  period_key: string
  label: string
  total: number
  open_or_active: number
  closed_or_resolved: number
}

export interface AnalyticsPartConsumptionItem {
  part_id: string
  part_name: string
  part_number: string
  unit: string
  consumed_quantity: number
  current_stock: number | null
  records_count: number
}

export type AnalyticsReportId =
  | 'devices_overview'
  | 'tickets_activity'
  | 'maintenance_operations'
  | 'inventory_consumption'
  | 'risk_profile'
  | 'qa_compliance'

export interface AnalyticsReportRow {
  id: string
  header: string
  value: string | number
  extra?: string
}

export interface AnalyticsReportSummary {
  id: AnalyticsReportId
  name: string
  category: string
  date_range_label: string
  generated_at: string
  summary: string
  csv_headers: string[]
  csv_rows: Array<Array<string | number>>
  detail_rows: AnalyticsReportRow[]
}

export interface AnalyticsSnapshot {
  hospital_id: string
  hospital_name: string
  generated_at: string
  applied_filters: {
    date_preset: AnalyticsDatePreset
    date_from: string | null
    date_to: string | null
    date_range_label: string
    department_id: string | null
  }
  departments: AnalyticsDepartmentOption[]
  kpis: AnalyticsKpis
  devices_by_category: AnalyticsChartDatum[]
  devices_by_status: Array<AnalyticsChartDatum & { status: Exclude<DeviceStatus, 'decommissioned'> }>
  tickets_by_status: Array<AnalyticsChartDatum & { status: TicketStatus }>
  tickets_trend: AnalyticsTrendPoint[]
  tickets_trend_granularity: 'day' | 'month'
  maintenance_by_type: AnalyticsChartDatum[]
  devices_by_risk_level: Array<AnalyticsChartDatum & { risk_level: RiskLevel | 'unassessed' }>
  qa_by_status: Array<AnalyticsChartDatum & { status: QAStatus }>
  qa_by_type: Array<AnalyticsChartDatum & { record_type: QARecordType }>
  parts_consumption: AnalyticsPartConsumptionItem[]
  reports: AnalyticsReportSummary[]
}

export interface AnalyticsService {
  getAnalyticsSnapshot(
    filters: AnalyticsFilters,
    caller: AnalyticsCallerContext,
    language?: Language,
  ): Promise<AnalyticsSnapshot>
}
