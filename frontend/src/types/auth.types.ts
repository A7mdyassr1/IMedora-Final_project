
export type UserRole =
  | 'admin'
  | 'biomedical_engineer'
  | 'technician'
  | 'department_user'

export interface AuthUser {
  id: string
  organization_id: string
  email: string
  full_name: string
    avatar_url?: string | null
  role: UserRole
  hospital_id: string
  hospital_name: string
  department_id: string | null
  department_name: string | null
  is_active: boolean
  created_at: string
}

export interface AuthSession {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user: AuthUser
}

export interface LoginCredentials {
  identifier: string
  password: string
}
