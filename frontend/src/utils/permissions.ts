
import type { UserRole } from '../types/auth.types'
import { lookup, unknownText } from './lookup'

export type Permission =
  | 'read_organization_data'
  | 'manage_structure'
  | 'manage_devices'
  | 'manage_device_catalog'
  | 'manage_users'

const rolePermissions: Record<UserRole, Permission[]> = {
  admin: [
    'read_organization_data',
    'manage_structure',
    'manage_devices',
    'manage_device_catalog',
    'manage_users',
  ],

  biomedical_engineer: [
    'read_organization_data',
    'manage_devices',
    'manage_device_catalog',
  ],

  technician: [
    'read_organization_data',
  ],

  department_user: [
    'read_organization_data',
  ],
}

export function hasPermission(
  role: UserRole,
  permission: Permission,
): boolean {
  return rolePermissions[role]?.includes(permission) ?? false
}

export function getRoleLabel(role: UserRole): string {
  const labels: Record<UserRole, string> = {
    admin: 'مسؤول النظام',
    biomedical_engineer: 'مهندس الأجهزة الطبية',
    technician: 'فني الأجهزة الطبية',
    department_user: 'مستخدم القسم',
  }

  return lookup(labels, role, 'role') ?? unknownText('ar')
}
