import { apiBlob, apiGet, apiSend, apiUpload, buildQuery } from '../../../services/apiClient'
import { emitDomainEvent } from '../../../services/domainEvents'
import { referenceService } from '../../../services/reference.service'
import type { CategoryResponse, DeviceModelResponse, ManufacturerResponse } from '../../../types/device.types'
import type { MaintenanceTypeResponse } from '../../../types/maintenance.types'

export type CatalogKind = 'device-categories' | 'manufacturers' | 'device-models'
export interface ModelInput { name: string; manufacturer_id: string; device_category_id: string }

/** Categories, manufacturers and models: engineers and administrators. Maintenance types: administrators (the backend decides). */
export const catalogService = {
  categories: (): Promise<CategoryResponse[]> => referenceService.categories(),
  manufacturers: (): Promise<ManufacturerResponse[]> => referenceService.manufacturers(),
  models: (): Promise<DeviceModelResponse[]> => referenceService.deviceModels(),
  types: () => apiGet<MaintenanceTypeResponse[]>('/maintenance-types'),
  createType: async (name: string) => {
    await apiSend('POST', '/maintenance-types', { name })
    emitDomainEvent('maintenance')
  },
  create: async (kind: CatalogKind, input: { name: string } | ModelInput) => {
    await apiSend('POST', `/${kind}`, input)
    emitDomainEvent('devices')
  },
  rename: async (kind: CatalogKind, id: string, name: string) => {
    await apiSend('PATCH', `/${kind}/${encodeURIComponent(id)}`, { name })
    emitDomainEvent('devices')
  },
  remove: async (kind: CatalogKind, id: string) => {
    await apiSend('DELETE', `/${kind}/${encodeURIComponent(id)}`)
    emitDomainEvent('devices')
  },
}

export type ImportKind = 'structure' | 'catalog' | 'devices' | 'maintenance_records'
export interface ImportSummary { total: number; create: number; update: number; unchanged: number; error: number }
export interface ImportPreview {
  id: string; kind: ImportKind; file_name: string | null; expires_at: string; summary: ImportSummary; can_confirm: boolean
  errors: { row: number; field: string; message: string }[]; errors_truncated: boolean
}

export const importService = {
  template: (kind: ImportKind) => apiBlob(`/imports/templates/${kind}?format=xlsx`),
  preview: (kind: ImportKind, file: File) => apiUpload<ImportPreview>(`/imports/${kind}/preview`, file),
  confirm: async (id: string) => {
    const result = await apiSend<{ summary: ImportSummary }>('POST', `/imports/${encodeURIComponent(id)}/confirm`)
    emitDomainEvent('devices', 'maintenance')
    return result
  },
  discard: (id: string) => apiSend<void>('DELETE', `/imports/${encodeURIComponent(id)}`),
}

export type AuditAction = 'insert' | 'update' | 'delete'
export interface AuditEntry {
  id: string; table_name: string; record_id: string; action: AuditAction; user_id: string | null; user_name: string | null
  user_email: string | null; old_values: Record<string, unknown> | null; new_values: Record<string, unknown> | null; created_at: string
}
export interface AuditFilters { table_name?: string; action?: string; created_from?: string; created_to?: string; page: number; page_size: number }

export const auditService = {
  list: (filters: AuditFilters) => apiGet<{ items: AuditEntry[]; total: number }>(`/audit-logs${buildQuery({ ...filters })}`),
}
