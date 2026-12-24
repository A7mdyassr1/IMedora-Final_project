import type { QADuePage, QARecord, QARecordPage, QAService, QASummary } from '../types/qualityAssurance.types'
import { apiGet, apiSend } from './apiClient'
import { emitDomainEvent } from './domainEvents'

const path = (id: string) => `/qa-records/${encodeURIComponent(id)}`

async function changed(request: Promise<QARecord>): Promise<QARecord> {
  const record = await request
  emitDomainEvent('qa', 'notifications')
  return record
}

export const qualityAssuranceService: QAService = {
  listRecords: (filters) => apiGet<QARecordPage>('/qa-records', { ...filters }),
  getRecord: (id) => apiGet(path(id)),
  listDeviceHistory: (deviceId, page, page_size, record_type) =>
    apiGet(`/devices/${encodeURIComponent(deviceId)}/qa-records`, { page, page_size, record_type }),
  getSummary: (hospital_id, includeArchived) =>
    apiGet<QASummary>('/qa-records/summary', { hospital_id, include_archived: includeArchived || undefined }),
  listDue: (filters) => apiGet<QADuePage>('/qa-records/due', { ...filters, include_archived: filters.include_archived || undefined }),
  createRecord: (input) => changed(apiSend('POST', '/qa-records', input)),
  updateRecord: (id, input) => changed(apiSend('PATCH', path(id), input)),
}
export type { QAService } from '../types/qualityAssurance.types'
