import type { RiskAssessment, RiskAssessmentPage, RiskService, RiskSummary } from '../types/risk.types'
import { apiGet, apiSend } from './apiClient'
import { emitDomainEvent } from './domainEvents'

const path = (id: string) => `/risk-assessments/${encodeURIComponent(id)}`

async function changed(request: Promise<RiskAssessment>): Promise<RiskAssessment> {
  const assessment = await request
  emitDomainEvent('risk', 'devices', 'notifications')
  return assessment
}

export const riskService: RiskService = {
  listAssessments: (filters) => apiGet<RiskAssessmentPage>('/risk-assessments', { ...filters }),
  getAssessment: (id) => apiGet(path(id)),
  listDeviceHistory: (deviceId, page, page_size) =>
    apiGet(`/devices/${encodeURIComponent(deviceId)}/risk-assessments`, { page, page_size }),
  getSummary: (hospital_id, includeArchived) =>
    apiGet<RiskSummary>('/risk-assessments/summary', { hospital_id, include_archived: includeArchived || undefined }),
  createAssessment: (input) => changed(apiSend('POST', '/risk-assessments', input)),
  correctAssessment: (id, input) => changed(apiSend('PATCH', path(id), input)),
}
export type { RiskService } from '../types/risk.types'
