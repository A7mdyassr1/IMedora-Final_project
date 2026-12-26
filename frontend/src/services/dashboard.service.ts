import type {
  DashboardCallerContext,
  DashboardData,
  DashboardService,
} from '../types/dashboard.types'
import type { DevicePage, DeviceResponse } from '../types/device.types'
import type {
  MaintenanceCallerContext,
  MaintenanceRecordResponse,
  MaintenanceScheduleResponse,
  Page,
} from '../types/maintenance.types'
import type { RiskCallerContext, RiskSummary } from '../types/risk.types'
import type { PaginatedTicketResponse, Ticket, TicketCallerContext } from '../types/ticket.types'
import { getLocalDateString, toLocalDateKey } from '../features/maintenance/dashboard/utils/maintenanceDate'
import { lookup, unknownText } from '../utils/lookup'
import { firstOnLiveDevices } from '../utils/liveDevices'
import { canReadMaintenance } from '../utils/maintenancePermissions'
import {
  OPEN_TICKET_STATUSES,
  TICKET_PRIORITY_LABELS,
  TICKET_STATUS_LABELS,
  formatMaintenanceTypeLabel,
} from '../utils/statusLabels'
import { fetchAllPages } from './apiClient'
import { deviceService } from './device.service'
import { maintenanceService } from './maintenance.service'
import { ticketService } from './ticket.service'
import { riskService } from './risk.service'

export interface DashboardDependencies {
  listDevices?: (params: {
    page?: number
    page_size?: number
    include_archived?: boolean
    is_admin?: boolean
    hospital_id?: string
  }) => Promise<DevicePage>
  listTickets?: (
    filters: { page?: number; page_size?: number; hospital_id?: string; sort?: 'created_at'; order?: 'desc' },
    caller: TicketCallerContext,
  ) => Promise<PaginatedTicketResponse>
  listSchedules?: (
    params: { page?: number; page_size?: number; hospital_id?: string; include_inactive?: boolean },
    caller: MaintenanceCallerContext,
  ) => Promise<Page<MaintenanceScheduleResponse>>
  listRecords?: (
    params: { page?: number; page_size?: number; hospital_id?: string; sort?: 'performed_at'; order?: 'desc' },
    caller: MaintenanceCallerContext,
  ) => Promise<Page<MaintenanceRecordResponse>>
  getRiskSummary?: (
    hospitalId: string | null,
    includeArchived: boolean,
    caller: RiskCallerContext,
  ) => Promise<RiskSummary>
  today?: () => string
}


export function createDashboardService(
  dependencies: DashboardDependencies = {},
): DashboardService {
  const deps: Required<DashboardDependencies> = {
    listDevices: dependencies.listDevices ?? ((params) => deviceService.listDevices(params)),
    listTickets: dependencies.listTickets ?? ((filters, caller) => ticketService.listTickets(filters, caller)),
    listSchedules:
      dependencies.listSchedules ??
      ((params, caller) => maintenanceService.listSchedules(params, caller)),
    listRecords:
      dependencies.listRecords ??
      ((params, caller) => maintenanceService.listRecords(params, caller)),
    getRiskSummary:
      dependencies.getRiskSummary ??
      ((hospitalId, includeArchived, caller) => riskService.getSummary(hospitalId, includeArchived, caller)),
    today: dependencies.today ?? (() => getLocalDateString()),
  }

  return {
    async getDashboardData(caller: DashboardCallerContext): Promise<DashboardData> {
      const today = deps.today()
      const isStaff = canReadMaintenance(caller.role)

      const ticketCaller: TicketCallerContext = {
        user_id: caller.user_id,
        full_name: caller.full_name,
        organization_id: caller.organization_id,
        hospital_id: caller.hospital_id,
        department_id: caller.department_id,
        role: caller.role,
      }

      const maintCaller: MaintenanceCallerContext = {
        user_id: caller.user_id,
        full_name: caller.full_name,
        organization_id: caller.organization_id,
        hospital_id: caller.hospital_id,
        role: caller.role,
      }

      const [rawDevices, rawTickets, rawSchedules, recentRecords, riskSummary] =
        await Promise.all([
          fetchAllPages<DeviceResponse>((page, page_size) =>
            deps.listDevices({
              page,
              page_size,
              include_archived: false,
              is_admin: caller.role === 'admin',
              hospital_id: caller.hospital_id,
            }),
          ),
          fetchAllPages<Ticket>((page, page_size) =>
            deps.listTickets(
              { page, page_size, hospital_id: caller.hospital_id, sort: 'created_at', order: 'desc' },
              ticketCaller,
            ),
          ),
          isStaff
            ? fetchAllPages<MaintenanceScheduleResponse>((page, page_size) =>
                deps.listSchedules(
                  { page, page_size, hospital_id: caller.hospital_id, include_inactive: false },
                  maintCaller,
                ),
              )
            : Promise.resolve<MaintenanceScheduleResponse[]>([]),
          isStaff
            ? firstOnLiveDevices((page, page_size) =>
                deps.listRecords(
                  { page, page_size, hospital_id: caller.hospital_id, sort: 'performed_at', order: 'desc' },
                  maintCaller,
                ), 5)
            : Promise.resolve<MaintenanceRecordResponse[]>([]),
          isStaff
            ? deps.getRiskSummary(caller.hospital_id, false, maintCaller)
            : Promise.resolve<RiskSummary>({
                total: 0,
                by_level: { low: 0, medium: 0, high: 0, critical: 0, unassessed: 0 },
                hospital_id: caller.hospital_id,
                include_archived: false,
              }),
        ])

      const hospitalDevices = rawDevices.filter(
        (device) =>
          device.organization_id === caller.organization_id &&
          device.hospital_id === caller.hospital_id &&
          !device.is_archived,
      )

      // Department users see their own tickets, which may be on a device outside their department's list.
      const liveDeviceIds = new Set(hospitalDevices.map((device) => device.id))
      const hospitalTickets = rawTickets.filter(
        (ticket) => ticket.hospital_id === caller.hospital_id && !ticket.is_deleted
          && (!isStaff || liveDeviceIds.has(ticket.device.id)),
      )

      const pendingMaintenance = rawSchedules.filter(
        (schedule) =>
          schedule.hospital_id === caller.hospital_id &&
          schedule.is_active &&
          !schedule.device.is_archived &&
          schedule.next_due_date <= today,
      ).length

      return {
        stats: {
          totalDevices: hospitalDevices.length,
          operationalDevices: hospitalDevices.filter((d) => d.status === 'active').length,
          maintenanceDevices: hospitalDevices.filter((d) => d.status === 'under_maintenance').length,
          outOfServiceDevices: hospitalDevices.filter((d) => d.status === 'out_of_service').length,
          pendingMaintenance,
          openTickets: hospitalTickets.filter((t) => OPEN_TICKET_STATUSES.has(t.status)).length,
          criticalRisks: riskSummary.by_level.critical,
        },
        recentMaintenance: recentRecords.map((record) => ({
          id: record.id,
          deviceName: record.device.name,
          deviceCode: record.device.device_code,
          department: record.device.department_name,
          maintenanceType: formatMaintenanceTypeLabel(record.maintenance_type.name),
          date: toLocalDateKey(record.performed_at) ?? record.performed_at.slice(0, 10),
          status: 'مكتملة',
        })),
        recentTickets: hospitalTickets.slice(0, 5).map((ticket) => ({
          id: ticket.id,
          number: ticket.number,
          title: ticket.description,
          department: `${ticket.device.name} · ${ticket.device.department_name}`,
          priority: lookup(TICKET_PRIORITY_LABELS, ticket.priority, 'ticket priority') ?? unknownText('ar'),
          status: lookup(TICKET_STATUS_LABELS, ticket.status, 'ticket status') ?? unknownText('ar'),
        })),
      }
    },
  }
}

export const dashboardService = createDashboardService()

export type {
  DashboardCallerContext, DashboardData, DashboardService, DashboardStats, RecentMaintenanceRecord, RecentTicket,
} from '../types/dashboard.types'
