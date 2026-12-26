export interface CurrentOrganization {
  id: string
  name: string
  code: string
  is_active: boolean
  logo_version?: string | null
}

export interface HospitalRecord {
  id: string
  name: string
  code: string
  address: string | null
  is_active: boolean
  logo_version?: string | null
}

export interface DepartmentRecord {
  id: string
  name: string
  hospital_id: string
}

export interface LocationRecord {
  id: string
  building: string | null
  floor: string | null
  room: string | null
  hospital_id: string
}

export interface LocationInput {
  hospital_id: string
  building?: string | null
  floor?: string | null
  room?: string | null
}
