import type { UserRole } from '../../types/auth.types'

export interface ManagedUser {
  id: string
  full_name: string
  email: string
  role: UserRole
  hospital_id: string
  hospital_name: string
  department_id: string | null
  department_name: string | null
  is_active: boolean
  created_at: string | null
}

export interface CreateUserInput {
  full_name: string
  email: string
  password: string
  role: UserRole
  hospital_id: string
  department_id?: string | null
}

export type UpdateUserInput = Partial<Pick<ManagedUser, 'full_name' | 'email' | 'role' | 'hospital_id' | 'department_id' | 'is_active'>>

export interface UserListResult {
  items: ManagedUser[]
  total: number
  summary: { total: number; active: number; inactive: number }
  hospitals: Array<{ id: string; name: string }>
}

export interface UserListQuery {
  page: number
  page_size: number
  q?: string
  role?: UserRole
  hospital_id?: string
  status?: 'active' | 'inactive'
  language?: 'ar' | 'en'
}
