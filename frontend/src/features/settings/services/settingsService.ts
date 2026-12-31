import { apiGet, apiSend, apiUpload } from '../../../services/apiClient'
import { referenceService } from '../../../services/reference.service'
import type { CurrentOrganization, DepartmentRecord, HospitalRecord, LocationInput, LocationRecord } from '../types'

const blankToNull = (value: string | null | undefined) => value?.trim() || null
const locationFields = (input: LocationInput) => ({
  building: blankToNull(input.building), floor: blankToNull(input.floor), room: blankToNull(input.room),
})

/** Organization profile, departments and locations. The backend allows changes by administrators only. */
export const settingsService = {
  getOrganization: () => apiGet<CurrentOrganization>('/organizations/current'),
  updateOrganization: (name: string) => apiSend<CurrentOrganization>('PATCH', '/organizations/current', { name: name.trim() }),
  uploadOrganizationLogo: (file: File) => apiUpload<CurrentOrganization>('/organizations/current/logo', file),
  deleteOrganizationLogo: () => apiSend<CurrentOrganization>('DELETE', '/organizations/current/logo'),
  uploadHospitalLogo: (id: string, file: File) => apiUpload<HospitalRecord>(`/hospitals/${encodeURIComponent(id)}/logo`, file),
  deleteHospitalLogo: (id: string) => apiSend<HospitalRecord>('DELETE', `/hospitals/${encodeURIComponent(id)}/logo`),
  listHospitals: (): Promise<HospitalRecord[]> => referenceService.hospitals(),
  updateHospital: (id: string, input: { name: string; address: string }) =>
    apiSend<HospitalRecord>('PATCH', `/hospitals/${encodeURIComponent(id)}`, { name: input.name.trim(), address: blankToNull(input.address) }),
  listDepartments: (): Promise<DepartmentRecord[]> => referenceService.departments(),
  createDepartment: (input: { name: string; hospital_id: string }) =>
    apiSend<DepartmentRecord>('POST', '/departments', { name: input.name.trim(), hospital_id: input.hospital_id }),
  updateDepartment: (id: string, name: string) =>
    apiSend<DepartmentRecord>('PATCH', `/departments/${encodeURIComponent(id)}`, { name: name.trim() }),
  deleteDepartment: (id: string) => apiSend<void>('DELETE', `/departments/${encodeURIComponent(id)}`),
  listLocations: (): Promise<LocationRecord[]> => referenceService.locations(),
  createLocation: (input: LocationInput) =>
    apiSend<LocationRecord>('POST', '/locations', { hospital_id: input.hospital_id, ...locationFields(input) }),
  updateLocation: (id: string, input: LocationInput) =>
    apiSend<LocationRecord>('PATCH', `/locations/${encodeURIComponent(id)}`, locationFields(input)),
  deleteLocation: (id: string) => apiSend<void>('DELETE', `/locations/${encodeURIComponent(id)}`),
}
