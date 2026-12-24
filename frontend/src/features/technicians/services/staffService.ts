import { apiGetAll } from '../../../services/apiClient'
import type { StaffMember, StaffQuery, StaffResponse } from '../types'

export const staffService = {
  /** Active technicians and engineers. All pages are read because the totals above the table cover every match. */
  async list(query: StaffQuery): Promise<StaffResponse> {
    const staff = await apiGetAll<StaffMember>('/staff', {
      hospital_id: query.hospital_id, role: query.role, q: query.q?.trim(), sort: query.sort,
    })
    const start = (query.page - 1) * query.page_size
    return {
      items: staff.slice(start, start + query.page_size),
      total: staff.length,
      page: query.page,
      page_size: query.page_size,
      summary: {
        total_staff: staff.length,
        technicians: staff.filter((person) => person.role === 'technician').length,
        open_assignments: staff.reduce((total, person) => total + person.open_assignments, 0),
      },
    }
  },
}
