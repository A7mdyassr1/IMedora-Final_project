import type {
  AmendmentInput, ClauseSet, ClausesResponse, CompanyInput, ContractAmendment, ContractDocument, ContractFilters, ContractPerformance,
  ContractSummary, ContractTerms, CoveredDevice, DeviceCoverage, HistoryEvent, MaintenanceCompany, MaintenanceContract, ProtocolState, Signatures,
} from '../types/contract.types'
import type { DeviceResponse } from '../types/device.types'
import type { MaintenanceRecordResponse, Page } from '../types/maintenance.types'
import { apiGet, apiGetAll, apiSend, apiUpload } from './apiClient'
import { emitDomainEvent } from './domainEvents'

const company = (id: string) => `/maintenance-companies/${encodeURIComponent(id)}`
const contract = (id: string) => `/maintenance-contracts/${encodeURIComponent(id)}`

async function changed<T>(request: Promise<T>): Promise<T> {
  const result = await request
  emitDomainEvent('contracts')
  return result
}

export const companyService = {
  list: (params: { page?: number; page_size?: number; search?: string; is_active?: boolean }) => apiGet<Page<MaintenanceCompany>>('/maintenance-companies', params),
  all: () => apiGetAll<MaintenanceCompany>('/maintenance-companies', { is_active: true }),
  get: (id: string) => apiGet<MaintenanceCompany>(company(id)),
  create: (input: CompanyInput) => changed(apiSend<MaintenanceCompany>('POST', '/maintenance-companies', input)),
  update: (id: string, input: CompanyInput) => changed(apiSend<MaintenanceCompany>('PATCH', company(id), input)),
  setLogo: (id: string, file: File | null) => changed(file ? apiUpload<MaintenanceCompany>(`${company(id)}/logo`, file) : apiSend<MaintenanceCompany>('DELETE', `${company(id)}/logo`)),
  devices: (id: string, page: number, page_size: number) => apiGet<Page<CoveredDevice>>(`${company(id)}/devices`, { page, page_size }),
  visits: (params: { company_id?: string; contract_id?: string; page: number; page_size: number }) => apiGet<Page<MaintenanceRecordResponse>>('/maintenance-records', params),
}

export const contractService = {
  list: (params: ContractFilters & { page?: number; page_size?: number; sort?: string; order?: string }) => apiGet<Page<MaintenanceContract>>('/maintenance-contracts', { ...params }),
  summary: (params: ContractFilters = {}) => apiGet<ContractSummary>('/maintenance-contracts/summary', { ...params }),
  get: (id: string) => apiGet<MaintenanceContract>(contract(id)),
  create: (input: ContractTerms & { hospital_id: string; device_ids: string[] }) => changed(apiSend<MaintenanceContract>('POST', '/maintenance-contracts', input)),
  update: (id: string, input: ContractTerms) => changed(apiSend<MaintenanceContract>('PATCH', contract(id), input)),
  sign: (id: string, input: Signatures & { protocol_language: 'ar' | 'en' }) => changed(apiSend<MaintenanceContract>('POST', `${contract(id)}/sign`, input)),
  cancel: (id: string, reason: string) => changed(apiSend<MaintenanceContract>('POST', `${contract(id)}/cancel`, { reason })),
  amend: (id: string, input: AmendmentInput) => changed(apiSend<ContractAmendment>('POST', `${contract(id)}/amendments`, input)),
  amendments: (id: string) => apiGet<ContractAmendment[]>(`${contract(id)}/amendments`),
  devices: (id: string) => apiGet<CoveredDevice[]>(`${contract(id)}/devices`),
  addDevices: (id: string, device_ids: string[]) => changed(apiSend<MaintenanceContract>('POST', `${contract(id)}/devices`, { device_ids })),
  removeDevice: (id: string, deviceId: string) => changed(apiSend<MaintenanceContract>('DELETE', `${contract(id)}/devices/${encodeURIComponent(deviceId)}`)),
  performance: (id: string) => apiGet<ContractPerformance>(`${contract(id)}/performance`),
  history: (id: string) => apiGet<HistoryEvent[]>(`${contract(id)}/history`),
  documents: (id: string) => apiGet<ContractDocument[]>(`${contract(id)}/documents`),
  uploadDocument: (id: string, file: File, kind: 'signed_scan' | 'other') => changed(apiUpload<ContractDocument[]>(`${contract(id)}/attachments`, file, { kind })),
  protocol: (id: string) => apiGet<ProtocolState>(`${contract(id)}/protocol`),
  clauses: (id: string) => apiGet<ClausesResponse>(`${contract(id)}/clauses`),
  setClauses: (id: string, clauses: ClauseSet | null) => clauses ? apiSend<ClausesResponse>('PUT', `${contract(id)}/clauses`, clauses) : apiSend<ClausesResponse>('DELETE', `${contract(id)}/clauses`),
  template: () => apiGet<ClausesResponse>('/protocol-template'),
  defaultTemplate: () => apiGet<ClausesResponse>('/protocol-template/default'),
  setTemplate: (clauses: ClauseSet) => apiSend<ClausesResponse>('PUT', '/protocol-template', clauses),
  forDevice: (deviceId: string) => apiGet<DeviceCoverage[]>(`/devices/${encodeURIComponent(deviceId)}/contracts`),
  hospitalDevices: (hospital_id: string) => apiGetAll<DeviceResponse>('/devices', { hospital_id }),
}
