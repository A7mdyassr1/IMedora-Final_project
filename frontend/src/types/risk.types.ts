import type { RiskLevel } from './device.types'

export type { RiskLevel }

export interface RiskCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  role: 'admin' | 'biomedical_engineer' | 'technician' | 'department_user'
}

export interface RiskAssessmentDevice {
  id: string
  device_code: string
  name: string
  department_id: string
  department_name: string
  is_archived: boolean
  current_risk_level: RiskLevel | null
}

export interface RiskAssessmentPerson {
  id: string
  name: string
  role: RiskCallerContext['role']
}

export interface RiskAssessment {
  id: string
  device: RiskAssessmentDevice
  hospital_id: string
  risk_level: RiskLevel
  notes: string | null
  assessed_at: string
  assessed_by: RiskAssessmentPerson
  created_at: string
  updated_at: string
}

export interface RiskAssessmentCreate {
  device_id: string
  risk_level: RiskLevel
  notes?: string | null
  assessed_at?: string
}

export interface RiskAssessmentUpdate {
  risk_level?: RiskLevel
  notes?: string | null
  assessed_at?: string
}

export interface RiskAssessmentFilters {
  page?: number
  page_size?: number
  device_id?: string
  hospital_id?: string
  risk_level?: RiskLevel
  assessed_by?: string
  assessed_from?: string
  assessed_to?: string
  sort?: 'assessed_at' | 'created_at' | 'risk_level'
  order?: 'asc' | 'desc'
}

export interface RiskAssessmentPage {
  items: RiskAssessment[]
  total: number
  page: number
  page_size: number
}

export interface RiskSummary {
  total: number
  by_level: Record<RiskLevel | 'unassessed', number>
  hospital_id: string | null
  include_archived: boolean
}

export interface RiskService {
  listAssessments(filters: RiskAssessmentFilters, caller: RiskCallerContext): Promise<RiskAssessmentPage>
  getAssessment(assessmentId: string, caller: RiskCallerContext): Promise<RiskAssessment>
  listDeviceHistory(deviceId: string, page: number, pageSize: number, caller: RiskCallerContext): Promise<RiskAssessmentPage>
  getSummary(hospitalId: string | null, includeArchived: boolean, caller: RiskCallerContext): Promise<RiskSummary>
  createAssessment(input: RiskAssessmentCreate, caller: RiskCallerContext): Promise<RiskAssessment>
  correctAssessment(assessmentId: string, input: RiskAssessmentUpdate, caller: RiskCallerContext): Promise<RiskAssessment>
}
