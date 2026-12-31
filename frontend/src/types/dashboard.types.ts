import type { UserRole } from './auth.types'

export interface DashboardCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  department_id: string | null
  role: UserRole
}

export interface DashboardStats {
  totalDevices: number
  operationalDevices: number
  maintenanceDevices: number
  outOfServiceDevices: number
  pendingMaintenance: number
  openTickets: number
  criticalRisks: number
}

export interface RecentMaintenanceRecord {
  id: string
  deviceName: string
  deviceCode: string
  department: string
  maintenanceType: string
  date: string
  status: string
}

export interface RecentTicket {
  id: string
  number: string
  title: string
  department: string
  priority: string
  status: string
}

export interface DashboardData {
  stats: DashboardStats
  recentMaintenance: RecentMaintenanceRecord[]
  recentTickets: RecentTicket[]
}

export interface DashboardService {
  getDashboardData(caller: DashboardCallerContext): Promise<DashboardData>
}
