import { apiGet, apiSend } from '../../../services/apiClient'
import { referenceService } from '../../../services/reference.service'
import type { CreateUserInput, ManagedUser, UpdateUserInput, UserListQuery, UserListResult } from '../types'

export const usersService = {
  async list(query: UserListQuery): Promise<UserListResult> {
    const filters = { q: query.q?.trim(), role: query.role, hospital_id: query.hospital_id }
    const count = (is_active: boolean) =>
      apiGet<{ total: number }>('/users', { ...filters, is_active, page: 1, page_size: 1 }).then((page) => page.total)
    const [page, active, inactive, hospitals] = await Promise.all([
      apiGet<{ items: ManagedUser[]; total: number }>('/users', {
        ...filters,
        is_active: query.status ? query.status === 'active' : undefined,
        page: query.page,
        page_size: query.page_size,
      }),
      query.status === 'inactive' ? 0 : count(true),
      query.status === 'active' ? 0 : count(false),
      referenceService.hospitals(),
    ])
    return { items: page.items, total: page.total, summary: { total: page.total, active, inactive }, hospitals }
  },
  get: (userId: string) => apiGet<ManagedUser>(`/users/${encodeURIComponent(userId)}`),
  create: (input: CreateUserInput) => apiSend<ManagedUser>('POST', '/users', input),
  resetPassword: (userId: string, new_password: string) =>
    apiSend<void>('POST', `/users/${encodeURIComponent(userId)}/reset-password`, { new_password }),
  update: (userId: string, input: UpdateUserInput) =>
    apiSend<ManagedUser>('PATCH', `/users/${encodeURIComponent(userId)}`, input),
}
