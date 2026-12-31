export type DeviceStatus =
  | 'active'
  | 'under_maintenance'
  | 'out_of_service'
  | 'decommissioned'

export type DeviceInputStatus = Exclude<DeviceStatus, 'decommissioned'>

export type Criticality = 'low' | 'medium' | 'high' | 'critical'

export type RiskLevel = 'low' | 'medium' | 'high' | 'critical'

export interface DeviceResponse {
  id: string
  organization_id: string
  hospital_id: string
  hospital_name: string
  department_id: string
  department_name: string
  location_id: string | null
  location: string | null
  device_model_id: string
  model_name: string
  manufacturer_id: string
  manufacturer_name: string
  category_id: string
  category_name: string
  device_code: string
  name: string
  serial_number: string | null
  qr_identifier: string
  status: DeviceStatus
  criticality: Criticality
  current_risk_level: RiskLevel | null
  installation_date: string | null
  warranty_expiry: string | null
  next_maintenance_due_date: string | null
  is_archived: boolean
  created_at: string
  updated_at: string
}

export interface DeviceCreate {
  hospital_id: string
  department_id: string
  location_id?: string | null
  device_model_id: string
  device_code: string
  name: string
  serial_number?: string | null
  qr_identifier?: string | null
  status?: DeviceInputStatus
  criticality?: Criticality
  installation_date?: string | null
  warranty_expiry?: string | null
}

export interface DeviceUpdate {
  department_id?: string
  location_id?: string | null
  device_model_id?: string
  device_code?: string
  name?: string
  serial_number?: string | null
  qr_identifier?: string
  status?: DeviceInputStatus
  criticality?: Criticality
  installation_date?: string | null
  warranty_expiry?: string | null
}

export interface DeviceFilters {
  hospital_id?: string
  department_id?: string
  category_id?: string
  manufacturer_id?: string
  model_id?: string
  status?: DeviceStatus
  criticality?: Criticality
  risk_level?: RiskLevel
  q?: string
  include_archived?: boolean
}

export type DeviceSortField =
  | 'name'
  | 'device_code'
  | 'status'
  | 'criticality'
  | 'created_at'
  | 'next_maintenance_due_date'

export type SortOrder = 'asc' | 'desc'

export interface DeviceListParams extends DeviceFilters {
  page?: number
  page_size?: number
  sort?: DeviceSortField
  order?: SortOrder
  /** Not sent: only administrators may set include_archived, and the backend checks the token. */
  is_admin?: boolean
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export type DevicePage = Page<DeviceResponse>

export interface CategoryResponse {
  id: string
  name: string
}

export interface ManufacturerResponse {
  id: string
  name: string
}

export interface DeviceModelResponse {
  id: string
  name: string
  manufacturer_id: string
  manufacturer_name: string
  device_category_id: string
  category_name: string
}

export interface DeviceSummaryResponse {
  access: 'limited'
  id: string
  device_code: string
  name: string
  qr_identifier: string
  status: DeviceStatus
  is_archived: boolean
  hospital_id: string
  hospital_name: string
  department_id: string
  department_name: string
  location_id: string | null
  location: string | null
  model_name: string
  manufacturer_name: string
  category_name: string
}

export interface DeviceService {
  listDevices(params?: DeviceListParams): Promise<DevicePage>
  getDeviceById(deviceId: string): Promise<DeviceResponse>
  getDeviceByQr(qrIdentifier: string): Promise<DeviceResponse>
  createDevice(input: DeviceCreate): Promise<DeviceResponse>
  updateDevice(deviceId: string, input: DeviceUpdate): Promise<DeviceResponse>
  archiveDevice(deviceId: string): Promise<DeviceResponse>
}
