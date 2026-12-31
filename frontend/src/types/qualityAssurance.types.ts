import type { UserRole } from './auth.types'
import type { RiskLevel } from './device.types'

export type QARecordType = 'inspection' | 'calibration' | 'compliance'
export type QAStatus = 'pass' | 'fail' | 'pending'

export interface QACallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  role: UserRole
}

export interface QADevice {
  id: string
  device_code: string
  name: string
  department_id: string
  department_name: string
  is_archived: boolean
  current_risk_level: RiskLevel | null
}

export interface QAPerformer {
  id: string
  name: string
  role: string
}

export interface QARecord {
  id: string
  device: QADevice
  hospital_id: string
  record_type: QARecordType
  status: QAStatus
  findings: string | null
  performed_at: string
  next_due_date: string | null
  performed_by: QAPerformer
  created_at: string
  updated_at: string
}

export interface QARecordCreate {
  device_id: string
  record_type: QARecordType
  status?: QAStatus
  findings?: string | null
  performed_at?: string
  next_due_date?: string | null
}

export interface QARecordUpdate {
  status?: QAStatus
  findings?: string | null
  performed_at?: string
  next_due_date?: string | null
}

export interface QARecordFilters {
  page?: number
  page_size?: number
  device_id?: string
  hospital_id?: string
  record_type?: QARecordType
  status?: QAStatus
  performed_by?: string
  performed_from?: string
  performed_to?: string
  due_after?: string
  due_before?: string
  sort?: 'performed_at' | 'next_due_date' | 'created_at'
  order?: 'asc' | 'desc'
}

export interface QARecordPage {
  items: QARecord[]
  total: number
  page: number
  page_size: number
}

export interface QASummary {
  total: number
  by_status: Record<QAStatus, number>
  by_type: Record<QARecordType, number>
  hospital_id: string | null
  include_archived: boolean
}

export interface QADueItem extends QARecord {
  due_status: 'overdue' | 'upcoming'
  days_until_due: number
}

export interface QADueFilters {
  page?: number
  page_size?: number
  within_days?: number
  include_overdue?: boolean
  hospital_id?: string
  record_type?: QARecordType
  device_id?: string
  include_archived?: boolean
}

export interface QADuePage extends QARecordPage {
  items: QADueItem[]
  today: string
  within_days: number
  include_overdue: boolean
}

export interface QAService {
  listRecords(filters: QARecordFilters, caller: QACallerContext): Promise<QARecordPage>
  getRecord(recordId: string, caller: QACallerContext): Promise<QARecord>
  listDeviceHistory(deviceId: string, page: number, pageSize: number, recordType: QARecordType | undefined, caller: QACallerContext): Promise<QARecordPage>
  getSummary(hospitalId: string | null, includeArchived: boolean, caller: QACallerContext): Promise<QASummary>
  listDue(filters: QADueFilters, caller: QACallerContext): Promise<QADuePage>
  createRecord(input: QARecordCreate, caller: QACallerContext): Promise<QARecord>
  updateRecord(recordId: string, input: QARecordUpdate, caller: QACallerContext): Promise<QARecord>
}
