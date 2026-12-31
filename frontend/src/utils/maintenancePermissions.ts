import type { UserRole } from '../types/auth.types'

export function canReadMaintenance(role: UserRole): boolean {
  return role === 'admin' || role === 'biomedical_engineer' || role === 'technician'
}

export function canCreateMaintenanceType(role: UserRole): boolean {
  return role === 'admin'
}

export function canCreateMaintenanceRecord(role: UserRole): boolean {
  return canReadMaintenance(role)
}

export function canCorrectMaintenanceRecord(role: UserRole): boolean {
  return role === 'admin' || role === 'biomedical_engineer'
}

export function canManageMaintenanceSchedules(role: UserRole): boolean {
  return role === 'admin' || role === 'biomedical_engineer'
}

export function canAddMaintenancePart(role: UserRole, isPerformer: boolean): boolean {
  return role === 'admin' || role === 'biomedical_engineer' ||
    (role === 'technician' && isPerformer)
}

export function canCorrectMaintenancePart(role: UserRole): boolean {
  return role === 'admin' || role === 'biomedical_engineer'
}
