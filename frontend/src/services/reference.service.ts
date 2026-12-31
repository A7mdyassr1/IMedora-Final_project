import type { CategoryResponse, DeviceModelResponse, ManufacturerResponse } from '../types/device.types'
import { apiGetAll } from './apiClient'

export interface HospitalOption { id: string; name: string; code: string; address: string | null; is_active: boolean }
export interface DepartmentOption { id: string; hospital_id: string; name: string }
export interface LocationOption {
  id: string
  hospital_id: string
  building: string | null
  floor: string | null
  room: string | null
  label: string | null
}

/** Hospital structure and device catalog lists used by forms and filters. */
export const referenceService = {
  hospitals: () => apiGetAll<HospitalOption>('/hospitals'),
  departments: (hospitalId?: string) => apiGetAll<DepartmentOption>('/departments', { hospital_id: hospitalId }),
  locations: (hospitalId?: string) => apiGetAll<LocationOption>('/locations', { hospital_id: hospitalId }),
  categories: () => apiGetAll<CategoryResponse>('/device-categories'),
  manufacturers: () => apiGetAll<ManufacturerResponse>('/manufacturers'),
  deviceModels: () => apiGetAll<DeviceModelResponse>('/device-models'),
}
