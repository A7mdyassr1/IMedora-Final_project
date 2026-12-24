import type { UserRole } from '../../types/auth.types'

export type AssignableRole = Extract<UserRole, 'technician' | 'biomedical_engineer'>

export interface StaffMember {
  id: string
  full_name: string
  email: string
  role: AssignableRole
  hospital_id: string
  hospital_name: string
  department_id: string | null
  department_name: string | null
  open_assignments: number
}

export interface StaffResponse {
  items: StaffMember[]
  total: number
  page: number
  page_size: number
  summary: {
    total_staff: number
    technicians: number
    open_assignments: number
  }
}

export interface StaffQuery {
  page: number
  page_size: number
  hospital_id?: string
  role?: AssignableRole
  q?: string
  sort?: 'name' | 'workload'
  language?: 'ar' | 'en'
}
