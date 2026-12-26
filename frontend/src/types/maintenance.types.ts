import type { CompanyRef } from './contract.types'
import type { UserRole } from './auth.types'
import type { PartCategory } from './inventory.types'

export interface MaintenanceTypeResponse {
  id: string
  name: string
}

export interface MaintenanceTypeCreate {
  name: string
}

export interface MaintenanceDeviceSummary {
  id: string
  device_code: string
  name: string
  department_id: string
  department_name: string
  is_archived: boolean
}

export interface MaintenancePerformer {
  id: string
  name: string
  role: string
}


export interface PartSummary {
  id: string
  name: string
  part_number: string
  unit: string
  name_en?: string | null
  category?: PartCategory
  main_photo_id?: string | null
  is_active?: boolean
}

export interface PartUse {
  part_id: string
  quantity: number
}

export interface UsedPart {
  id: string
  part: PartSummary
  quantity: number
  /** Average cost at the moment of use; null = no price, or hidden. */
  unit_cost?: string | null
  cost?: string | null
  created_at: string
  updated_at: string
}

export interface MaintenanceScheduleResponse {
  id: string
  device: MaintenanceDeviceSummary
  hospital_id: string
  maintenance_type: MaintenanceTypeResponse
  frequency_days: number
  next_due_date: string
  last_performed_date: string | null
  is_active: boolean
  is_overdue: boolean
  created_at: string
  updated_at: string
}

export interface MaintenanceScheduleCreate {
  device_id: string
  maintenance_type_id: string
  frequency_days: number
  next_due_date: string
}

export interface MaintenanceScheduleUpdate {
  frequency_days?: number
  next_due_date?: string
  is_active?: boolean
}

export interface MaintenanceRecordResponse {
  id: string
  device: MaintenanceDeviceSummary
  hospital_id: string
  maintenance_type: MaintenanceTypeResponse
  ticket_id: string | null
  ticket_number: string | null
  schedule_id: string | null
  performed_by: MaintenancePerformer
  /** Company visit: who did the work, and under which contract. */
  contract?: { id: string; contract_number: string; title: string } | null
  company?: CompanyRef | null
  external_technician?: string | null
  /** Legacy alias retained for existing maintenance history consumers. */
  description: string
  performed_at: string
  parts: UsedPart[]
  parts_cost?: string | null
  parts_without_price?: number | null
  prices_hidden?: boolean
  created_at: string
  updated_at: string
}

export interface MaintenanceRecordCreate {
  device_id: string
  maintenance_type_id: string
  /** Legacy alias accepted while existing callers migrate to work_performed. */
  description: string
  performed_at?: string | null
  ticket_id?: string | null
  schedule_id?: string | null
  contract_id?: string | null
  company_id?: string | null
  external_technician?: string | null
  parts?: PartUse[]
}

export interface MaintenanceRecordUpdate {
  /** Legacy alias retained for existing maintenance history consumers. */
  description?: string | null
  performed_at?: string | null
}

export interface PartUseUpdate {
  quantity: number
}

export interface MaintenanceRecordFilters {
  device_id?: string
  hospital_id?: string
  department_id?: string
  maintenance_type_id?: string
  performed_by?: string
  ticket_id?: string
  schedule_id?: string
  performed_from?: string
  performed_to?: string
}

export type MaintenanceRecordSortField = 'performed_at' | 'created_at'
export type MaintenanceScheduleSortField = 'next_due_date' | 'created_at' | 'frequency_days'
export type MaintenanceSortOrder = 'asc' | 'desc'

export interface MaintenanceRecordListParams extends MaintenanceRecordFilters {
  page?: number
  page_size?: number
  sort?: MaintenanceRecordSortField
  order?: MaintenanceSortOrder
}

export interface MaintenanceScheduleFilters {
  device_id?: string
  hospital_id?: string
  department_id?: string
  maintenance_type_id?: string
  due_before?: string
  overdue?: boolean
  include_inactive?: boolean
}

export interface MaintenanceScheduleListParams extends MaintenanceScheduleFilters {
  page?: number
  page_size?: number
  sort?: MaintenanceScheduleSortField
  order?: MaintenanceSortOrder
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

/** The signed-in user, for showing or hiding actions. The backend takes identity and scope from the token. */
export interface MaintenanceCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  role: UserRole
}


/** Stock shown when adding a part to a record. */
export interface MaintenancePartStock {
  hospital_id: string
  part: PartSummary
  quantity_on_hand: number
  reorder_threshold?: number | null
}

export interface MaintenanceService {
  listTypes(caller: MaintenanceCallerContext): Promise<MaintenanceTypeResponse[]>
  createType(input: MaintenanceTypeCreate, caller: MaintenanceCallerContext): Promise<MaintenanceTypeResponse>
  listSchedules(params: MaintenanceScheduleListParams, caller: MaintenanceCallerContext): Promise<Page<MaintenanceScheduleResponse>>
  getSchedule(scheduleId: string, caller: MaintenanceCallerContext): Promise<MaintenanceScheduleResponse>
  listDeviceSchedules(deviceId: string, page: number, pageSize: number, caller: MaintenanceCallerContext): Promise<Page<MaintenanceScheduleResponse>>
  createSchedule(input: MaintenanceScheduleCreate, caller: MaintenanceCallerContext): Promise<MaintenanceScheduleResponse>
  updateSchedule(scheduleId: string, input: MaintenanceScheduleUpdate, caller: MaintenanceCallerContext): Promise<MaintenanceScheduleResponse>
  listRecords(params: MaintenanceRecordListParams, caller: MaintenanceCallerContext): Promise<Page<MaintenanceRecordResponse>>
  getRecord(recordId: string, caller: MaintenanceCallerContext): Promise<MaintenanceRecordResponse>
  listDeviceRecords(deviceId: string, page: number, pageSize: number, maintenanceTypeId: string | undefined, caller: MaintenanceCallerContext): Promise<Page<MaintenanceRecordResponse>>
  createRecord(input: MaintenanceRecordCreate, caller: MaintenanceCallerContext): Promise<MaintenanceRecordResponse>
  updateRecord(recordId: string, input: MaintenanceRecordUpdate, caller: MaintenanceCallerContext): Promise<MaintenanceRecordResponse>
  addPart(recordId: string, input: PartUse, caller: MaintenanceCallerContext): Promise<MaintenanceRecordResponse>
  updatePart(recordId: string, partId: string, input: PartUseUpdate, caller: MaintenanceCallerContext): Promise<MaintenanceRecordResponse>
  removePart(recordId: string, partId: string, caller: MaintenanceCallerContext): Promise<MaintenanceRecordResponse>
}
