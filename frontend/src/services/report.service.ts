import { apiFile } from './apiClient'

export type ReportType = 'maintenance_record' | 'maintenance_records' | 'preventive_schedule' | 'device_history' | 'tickets' | 'contract_performance' | 'contracts'
  | 'inventory_stock' | 'stock_movements' | 'parts_usage' | 'purchase_list' | 'stock_count'
export type ReportFilters = Record<string, string | string[] | boolean | undefined>
export interface ReportRequest { type: ReportType; language: 'ar' | 'en'; format: 'pdf' | 'xlsx'; filters: ReportFilters }

/** Issues a numbered report. The file's name is its number. Times are printed in this device's time zone, like on screen. */
export function issueReport({ filters, ...request }: ReportRequest): Promise<File> {
  const used = Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== '' && value !== false))
  return apiFile('/reports', { ...request, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Africa/Cairo', filters: used })
}
