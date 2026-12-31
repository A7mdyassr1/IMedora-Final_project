import type { UserRole } from '../types/auth.types'

export function canManageUsers(role: UserRole | null | undefined): boolean {
  return role === 'admin'
}

export function canManageTechnicians(role: UserRole | null | undefined): boolean {
  return role === 'admin' || role === 'biomedical_engineer'
}

/** Device catalog and data import: the backend's CanManageAssets. */
export function canManageCatalog(role: UserRole | null | undefined): boolean {
  return role === 'admin' || role === 'biomedical_engineer'
}

export function canManageSystemSettings(role: UserRole | null | undefined): boolean {
  return role === 'admin'
}
