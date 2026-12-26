import type {
  MaintenanceRecordResponse, MaintenanceScheduleResponse, MaintenanceService, MaintenanceTypeResponse, Page,
} from '../types/maintenance.types'
import { apiGet, apiSend } from './apiClient'
import { emitDomainEvent, type DomainTopic } from './domainEvents'

const recordPath = (id: string) => `/maintenance-records/${encodeURIComponent(id)}`
const schedulePath = (id: string) => `/maintenance-schedules/${encodeURIComponent(id)}`

async function changed<T>(request: Promise<T>, ...topics: DomainTopic[]): Promise<T> {
  const result = await request
  emitDomainEvent(...topics)
  return result
}

export const maintenanceService: MaintenanceService = {
  listTypes: () => apiGet<MaintenanceTypeResponse[]>('/maintenance-types'),
  createType: (input) => changed(apiSend('POST', '/maintenance-types', input), 'maintenance'),
  listSchedules: (params) => apiGet<Page<MaintenanceScheduleResponse>>('/maintenance-schedules', { ...params }),
  getSchedule: (id) => apiGet(schedulePath(id)),
  listDeviceSchedules: (deviceId, page, page_size) =>
    apiGet(`/devices/${encodeURIComponent(deviceId)}/maintenance-schedules`, { page, page_size }),
  createSchedule: (input) => changed(apiSend('POST', '/maintenance-schedules', input), 'maintenance'),
  updateSchedule: (id, input) => changed(apiSend('PATCH', schedulePath(id), input), 'maintenance'),
  listRecords: (params) => apiGet<Page<MaintenanceRecordResponse>>('/maintenance-records', { ...params }),
  getRecord: (id) => apiGet(recordPath(id)),
  listDeviceRecords: (deviceId, page, page_size, maintenance_type_id) =>
    apiGet(`/devices/${encodeURIComponent(deviceId)}/maintenance-records`, { page, page_size, maintenance_type_id }),
  createRecord: (input) => changed(apiSend('POST', '/maintenance-records', input), 'maintenance', 'inventory'),
  updateRecord: (id, input) => changed(apiSend('PATCH', recordPath(id), input), 'maintenance'),
  addPart: (id, input) => changed(apiSend('POST', `${recordPath(id)}/parts`, input), 'maintenance', 'inventory'),
  updatePart: (id, partId, input) =>
    changed(apiSend('PATCH', `${recordPath(id)}/parts/${encodeURIComponent(partId)}`, input), 'maintenance', 'inventory'),
  removePart: (id, partId) =>
    changed(apiSend('DELETE', `${recordPath(id)}/parts/${encodeURIComponent(partId)}`), 'maintenance', 'inventory'),
}
export type { MaintenanceService } from '../types/maintenance.types'
