import type {
  AnalyticsCallerContext,
  AnalyticsChartDatum,
  AnalyticsDatePreset,
  AnalyticsFilters,
  AnalyticsPartConsumptionItem,
  AnalyticsReportSummary,
  AnalyticsService,
  AnalyticsSnapshot,
  AnalyticsTrendPoint,
} from '../types/analytics.types'
import type { DevicePage, DeviceResponse, DeviceStatus, RiskLevel } from '../types/device.types'
import type { InventoryItem } from '../types/inventory.types'
import type {
  MaintenanceCallerContext,
  MaintenanceRecordResponse,
  MaintenanceScheduleResponse,
  Page,
} from '../types/maintenance.types'
import type {
  QACallerContext,
  QARecord,
  QARecordPage,
  QARecordType,
  QAStatus,
} from '../types/qualityAssurance.types'
import type {
  RiskAssessment,
  RiskAssessmentPage,
  RiskCallerContext,
} from '../types/risk.types'
import type {
  PaginatedTicketResponse,
  Ticket,
  TicketCallerContext,
  TicketStatus,
} from '../types/ticket.types'
import { getLocalDateString, toLocalDateKey } from '../features/maintenance/dashboard/utils/maintenanceDate'
import { getLanguageLocale } from '../locales/direction.utils'
import {
  displayDemoMaintenanceText,
  displayDemoPersonName,
  displayDepartmentName,
  displayDeviceCategory,
  displayDeviceName,
  displayHospitalName,
  displayInventoryStatus,
  displayPart,
  displayPartUnitLabel,
  displayQAStatus,
  displayQAType,
  displayRiskLevel,
  displayTicketPriority,
  displayTicketStatus,
} from '../locales/displayLabels'
import type { Language } from '../locales/translations'
import { canReadMaintenance } from '../utils/maintenancePermissions'
import {
  OPEN_TICKET_STATUSES,
  formatMaintenanceTypeLabel,
} from '../utils/statusLabels'
import { onLiveDevices } from '../utils/liveDevices'
import { fetchAllPages } from './apiClient'
import { deviceService } from './device.service'
import { inventoryService } from './inventory.service'
import { maintenanceService } from './maintenance.service'
import { ticketService } from './ticket.service'
import { qualityAssuranceService } from './qualityAssurance.service'
import { riskService } from './risk.service'

export interface AnalyticsDependencies {
  listDevices?: (params: {
    page?: number
    page_size?: number
    include_archived?: boolean
    is_admin?: boolean
    hospital_id?: string
  }) => Promise<DevicePage>
  listTickets?: (
    filters: { page?: number; page_size?: number; hospital_id?: string; include_deleted?: boolean },
    caller: TicketCallerContext,
  ) => Promise<PaginatedTicketResponse>
  listMaintenanceSchedules?: (
    params: { page?: number; page_size?: number; hospital_id?: string; include_inactive?: boolean },
    caller: MaintenanceCallerContext,
  ) => Promise<Page<MaintenanceScheduleResponse>>
  listMaintenanceRecords?: (
    params: { page?: number; page_size?: number; hospital_id?: string },
    caller: MaintenanceCallerContext,
  ) => Promise<Page<MaintenanceRecordResponse>>
  listInventory?: (caller: MaintenanceCallerContext) => Promise<InventoryItem[]>
  listRiskAssessments?: (
    filters: { page?: number; page_size?: number; hospital_id?: string },
    caller: RiskCallerContext,
  ) => Promise<RiskAssessmentPage>
  listQARecords?: (
    filters: { page?: number; page_size?: number; hospital_id?: string },
    caller: QACallerContext,
  ) => Promise<QARecordPage>
  today?: () => string
  now?: () => string
}

const DEVICE_STATUS_ORDER: Array<Exclude<DeviceStatus, 'decommissioned'>> = [
  'active',
  'under_maintenance',
  'out_of_service',
]

const DEVICE_STATUS_COLORS: Record<Exclude<DeviceStatus, 'decommissioned'>, string> = {
  active: '#149978',
  under_maintenance: '#e6a23c',
  out_of_service: '#dc4545',
}

const TICKET_STATUS_ORDER: TicketStatus[] = [
  'open',
  'assigned',
  'in_progress',
  'waiting_for_parts',
  'resolved',
  'closed',
  'cancelled',
]

const TICKET_STATUS_COLORS: Record<TicketStatus, string> = {
  open: '#0284c7',
  assigned: '#0d9488',
  in_progress: '#d97706',
  waiting_for_parts: '#ea580c',
  resolved: '#16a34a',
  closed: '#475569',
  cancelled: '#dc2626',
}

const RISK_LEVEL_ORDER: Array<RiskLevel | 'unassessed'> = [
  'critical',
  'high',
  'medium',
  'low',
  'unassessed',
]

function getDeviceStatusAnalyticsLabel(status: Exclude<DeviceStatus, 'decommissioned'>, language: Language): string {
  if (language === 'en') {
    if (status === 'active') return 'Operational'
    if (status === 'under_maintenance') return 'Under maintenance'
    return 'Out of service'
  }
  if (status === 'active') return 'يعمل بكفاءة'
  if (status === 'under_maintenance') return 'تحت الصيانة'
  return 'خارج الخدمة'
}

function getAnalyticsRiskLabel(level: RiskLevel | 'unassessed', language: Language): string {
  if (level === 'unassessed') return language === 'en' ? 'Unassessed' : 'غير مقيّم'
  return displayRiskLevel(level, language)
}

function getMaintenanceTypeAnalyticsLabel(name: string, language: Language): string {
  const normalized = name.trim().toLowerCase()
  if (language === 'en') {
    if (normalized === 'preventive') return 'Preventive maintenance'
    if (normalized === 'corrective') return 'Corrective maintenance'
    return name
  }
  return formatMaintenanceTypeLabel(name)
}

const RISK_LEVEL_COLORS: Record<RiskLevel | 'unassessed', string> = {
  critical: '#dc4545',
  high: '#ea580c',
  medium: '#e6a23c',
  low: '#149978',
  unassessed: '#94a3b8',
}

const QA_STATUS_ORDER: QAStatus[] = ['pass', 'pending', 'fail']
const QA_STATUS_COLORS: Record<QAStatus, string> = {
  pass: '#149978',
  pending: '#e6a23c',
  fail: '#dc4545',
}

const QA_TYPE_ORDER: QARecordType[] = ['inspection', 'calibration', 'compliance']

const CATEGORY_COLORS = ['#149978', '#173b50', '#5bd6c4', '#e6a23c', '#7795a5', '#0ea5e9']

function fail(message: string): never {
  throw new Error(message)
}

function shiftCalendarDays(baseDate: string, deltaDays: number): string {
  const [year, month, day] = baseDate.split('-').map(Number)
  const date = new Date(year, month - 1, day + deltaDays)
  return getLocalDateString(date)
}

function isValidCalendarDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [y, m, d] = value.split('-').map(Number)
  const check = new Date(y, m - 1, d)
  return check.getFullYear() === y && check.getMonth() === m - 1 && check.getDate() === d
}

function resolveDateRange(
  filters: AnalyticsFilters,
  today: string,
  language: Language = 'ar',
): { dateFrom: string | null; dateTo: string | null; label: string } {
  const isEn = language === 'en'
  const preset: AnalyticsDatePreset = filters.date_preset ?? 'all'
  if (preset === 'all') {
    return { dateFrom: null, dateTo: null, label: isEn ? 'All periods' : 'كل الفترات' }
  }
  if (preset === 'last_7_days') {
    const dateFrom = shiftCalendarDays(today, -6)
    return { dateFrom, dateTo: today, label: isEn ? `Last 7 days (${dateFrom} to ${today})` : `آخر ٧ أيام (${dateFrom} إلى ${today})` }
  }
  if (preset === 'last_30_days') {
    const dateFrom = shiftCalendarDays(today, -29)
    return { dateFrom, dateTo: today, label: isEn ? `Last 30 days (${dateFrom} to ${today})` : `آخر ٣٠ يومًا (${dateFrom} إلى ${today})` }
  }
  if (preset === 'last_90_days') {
    const dateFrom = shiftCalendarDays(today, -89)
    return { dateFrom, dateTo: today, label: isEn ? `Last 90 days (${dateFrom} to ${today})` : `آخر ٩٠ يومًا (${dateFrom} إلى ${today})` }
  }

  const from = filters.date_from?.trim() || null
  const to = filters.date_to?.trim() || null
  if (from && !isValidCalendarDate(from)) fail(isEn ? 'Invalid start date.' : 'تاريخ البداية غير صالح.')
  if (to && !isValidCalendarDate(to)) fail(isEn ? 'Invalid end date.' : 'تاريخ النهاية غير صالح.')
  if (from && to && from > to) fail(isEn ? 'Start date must be before or equal to end date.' : 'يجب أن يكون تاريخ البداية قبل أو مساويًا لتاريخ النهاية.')
  if (!from && !to) return { dateFrom: null, dateTo: null, label: isEn ? 'All periods' : 'كل الفترات' }
  if (from && to) return { dateFrom: from, dateTo: to, label: isEn ? `From ${from} to ${to}` : `من ${from} إلى ${to}` }
  if (from) return { dateFrom: from, dateTo: null, label: isEn ? `From ${from}` : `من ${from}` }
  return { dateFrom: null, dateTo: to, label: isEn ? `Until ${to}` : `حتى ${to}` }
}

function isInDateRange(
  value: string | null | undefined,
  dateFrom: string | null,
  dateTo: string | null,
): boolean {
  if (!dateFrom && !dateTo) return true
  if (!value) return false
  const day = toLocalDateKey(value)
  if (!day) return false
  if (dateFrom && day < dateFrom) return false
  if (dateTo && day > dateTo) return false
  return true
}

function buildTicketTrend(
  tickets: Ticket[],
  dateFrom: string | null,
  dateTo: string | null,
  language: Language = 'ar',
): { points: AnalyticsTrendPoint[]; granularity: 'day' | 'month' } {
  const locale = getLanguageLocale(language)
  if (tickets.length === 0) {
    return { points: [], granularity: 'day' }
  }

  const datedTickets = tickets
    .map((ticket) => ({ ticket, day: toLocalDateKey(ticket.created_at) }))
    .filter((entry): entry is { ticket: Ticket; day: string } => entry.day !== null)

  if (datedTickets.length === 0) {
    return { points: [], granularity: 'day' }
  }

  let spanDays = 60
  if (dateFrom && dateTo) {
    const [fy, fm, fd] = dateFrom.split('-').map(Number)
    const [ty, tm, td] = dateTo.split('-').map(Number)
    spanDays = Math.floor((Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86_400_000) + 1
  } else {
    const days = datedTickets.map((entry) => entry.day).sort()
    const first = days[0]
    const last = days[days.length - 1]
    const [fy, fm, fd] = first.split('-').map(Number)
    const [ty, tm, td] = last.split('-').map(Number)
    spanDays = Math.floor((Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86_400_000) + 1
  }

  const granularity: 'day' | 'month' = spanDays <= 31 ? 'day' : 'month'
  const buckets = new Map<string, AnalyticsTrendPoint>()

  for (const { ticket, day } of datedTickets) {
    const key = granularity === 'day' ? day : day.slice(0, 7)
    const existing = buckets.get(key) ?? {
      period_key: key,
      label:
        granularity === 'day'
          ? new Date(`${day}T00:00:00`).toLocaleDateString(locale, {
              day: 'numeric',
              month: 'short',
            })
          : new Date(`${key}-01T00:00:00`).toLocaleDateString(locale, {
              month: 'short',
              year: 'numeric',
            }),
      total: 0,
      open_or_active: 0,
      closed_or_resolved: 0,
    }
    existing.total += 1
    if (OPEN_TICKET_STATUSES.has(ticket.status)) existing.open_or_active += 1
    if (ticket.status === 'closed' || ticket.status === 'resolved') existing.closed_or_resolved += 1
    buckets.set(key, existing)
  }

  return {
    granularity,
    points: [...buckets.values()].sort((a, b) => a.period_key.localeCompare(b.period_key)),
  }
}


export class AnalyticsAggregator implements AnalyticsService {
  private readonly deps: Required<AnalyticsDependencies>

  constructor(deps: AnalyticsDependencies = {}) {
    this.deps = {
      listDevices: deps.listDevices ?? ((params) => deviceService.listDevices(params)),
      listTickets: deps.listTickets ?? ((filters, caller) => ticketService.listTickets(filters, caller)),
      listMaintenanceSchedules:
        deps.listMaintenanceSchedules ??
        ((params, caller) => maintenanceService.listSchedules(params, caller)),
      listMaintenanceRecords:
        deps.listMaintenanceRecords ??
        ((params, caller) => maintenanceService.listRecords(params, caller)),
      listInventory: deps.listInventory ?? ((caller) => inventoryService.listInventory(caller)),
      listRiskAssessments:
        deps.listRiskAssessments ?? ((filters, caller) => riskService.listAssessments(filters, caller)),
      listQARecords:
        deps.listQARecords ?? ((filters, caller) => qualityAssuranceService.listRecords(filters, caller)),
      today: deps.today ?? (() => getLocalDateString()),
      now: deps.now ?? (() => new Date().toISOString()),
    }
  }

  async getAnalyticsSnapshot(
    filters: AnalyticsFilters,
    caller: AnalyticsCallerContext,
    language: Language = 'ar',
  ): Promise<AnalyticsSnapshot> {
    const isEn = language === 'en'
    const notSpecified = isEn ? 'Not specified' : 'غير محدد'
    if (!canReadMaintenance(caller.role)) {
      return fail(
        isEn
          ? 'Reports and analytics are only available to system administrators, biomedical engineers, and technicians.'
          : 'التقارير والتحليلات متاحة فقط لمسؤول النظام ومهندسي وفنيي الأجهزة الطبية.',
      )
    }

    const today = this.deps.today()
    const generatedAt = this.deps.now()
    const { dateFrom, dateTo, label: dateRangeLabel } = resolveDateRange(filters, today, language)
    const selectedDepartmentId = filters.department_id?.trim() || null

    const ticketCaller: TicketCallerContext = {
      user_id: caller.user_id,
      full_name: caller.full_name,
      organization_id: caller.organization_id,
      hospital_id: caller.hospital_id,
      department_id: caller.department_id,
      role: caller.role,
    }

    const maintenanceCaller: MaintenanceCallerContext = {
      user_id: caller.user_id,
      full_name: caller.full_name,
      organization_id: caller.organization_id,
      hospital_id: caller.hospital_id,
      role: caller.role,
    }

    const riskCaller: RiskCallerContext = { ...maintenanceCaller }
    const qaCaller: QACallerContext = { ...maintenanceCaller }

    // Fetch strictly within caller's organization and active hospital scope (even for admin).
    const [
      rawDevices,
      rawTickets,
      rawSchedules,
      rawMaintRecords,
      rawInventory,
      rawRiskAssessments,
      rawQARecords,
    ] = await Promise.all([
      fetchAllPages<DeviceResponse>((page, page_size) =>
        this.deps.listDevices({
          page,
          page_size,
          include_archived: false,
          is_admin: caller.role === 'admin',
          hospital_id: caller.hospital_id,
        }),
      ),
      fetchAllPages<Ticket>((page, page_size) =>
        this.deps.listTickets(
          { page, page_size, hospital_id: caller.hospital_id, include_deleted: false },
          ticketCaller,
        ),
      ),
      fetchAllPages<MaintenanceScheduleResponse>((page, page_size) =>
        this.deps.listMaintenanceSchedules(
          { page, page_size, hospital_id: caller.hospital_id, include_inactive: false },
          maintenanceCaller,
        ),
      ),
      fetchAllPages<MaintenanceRecordResponse>((page, page_size) =>
        this.deps.listMaintenanceRecords(
          { page, page_size, hospital_id: caller.hospital_id },
          maintenanceCaller,
        ),
      ),
      this.deps.listInventory(maintenanceCaller),
      fetchAllPages<RiskAssessment>((page, page_size) =>
        this.deps.listRiskAssessments(
          { page, page_size, hospital_id: caller.hospital_id },
          riskCaller,
        ),
      ),
      fetchAllPages<QARecord>((page, page_size) =>
        this.deps.listQARecords(
          { page, page_size, hospital_id: caller.hospital_id },
          qaCaller,
        ),
      ),
    ])

    // Strict hospital & organization enforcement (administrators do not bypass hospital scope here)
    const hospitalDevices = rawDevices.filter(
      (device) =>
        device.organization_id === caller.organization_id &&
        device.hospital_id === caller.hospital_id &&
        !device.is_archived,
    )

    const departmentsMap = new Map<string, string>()
    for (const device of hospitalDevices) {
      if (!departmentsMap.has(device.department_id)) {
        departmentsMap.set(device.department_id, device.department_name)
      }
    }
    const departments = [...departmentsMap.entries()]
      .map(([id, name]) => ({ id, name: displayDepartmentName(name, language) }))
      .sort((a, b) => a.name.localeCompare(b.name, isEn ? 'en' : 'ar'))

    const scopedDevices = hospitalDevices.filter(
      (device) => !selectedDepartmentId || device.department_id === selectedDepartmentId,
    )

    // A ticket does not say whether its device is archived: the devices in use are the ones listed above.
    const liveDeviceIds = new Set(hospitalDevices.map((device) => device.id))
    const hospitalTickets = rawTickets.filter(
      (ticket) =>
        liveDeviceIds.has(ticket.device.id) &&
        ticket.hospital_id === caller.hospital_id &&
        !ticket.is_deleted &&
        (!selectedDepartmentId || ticket.device.department_id === selectedDepartmentId) &&
        isInDateRange(ticket.created_at, dateFrom, dateTo),
    )

    const overdueSchedules = rawSchedules.filter(
      (schedule) =>
        schedule.hospital_id === caller.hospital_id &&
        schedule.is_active &&
        !schedule.device.is_archived &&
        schedule.next_due_date < today &&
        (!selectedDepartmentId || schedule.device.department_id === selectedDepartmentId) &&
        isInDateRange(schedule.next_due_date, dateFrom, dateTo),
    )

    const maintenanceRecords = onLiveDevices(rawMaintRecords).filter(
      (record) =>
        record.hospital_id === caller.hospital_id &&
        (!selectedDepartmentId || record.device.department_id === selectedDepartmentId) &&
        isInDateRange(record.performed_at, dateFrom, dateTo),
    )

    const inventoryItems = rawInventory.filter(
      (item) =>
        item.organization_id === caller.organization_id &&
        item.hospital_id === caller.hospital_id,
    )

    const riskAssessments = onLiveDevices(rawRiskAssessments).filter(
      (assessment) =>
        assessment.hospital_id === caller.hospital_id &&
        (!selectedDepartmentId || assessment.device.department_id === selectedDepartmentId) &&
        isInDateRange(assessment.assessed_at, dateFrom, dateTo),
    )

    const qaRecords = onLiveDevices(rawQARecords).filter(
      (record) =>
        record.hospital_id === caller.hospital_id &&
        (!selectedDepartmentId || record.device.department_id === selectedDepartmentId) &&
        isInDateRange(record.performed_at, dateFrom, dateTo),
    )

    // KPIs
    const activeDevices = scopedDevices.filter((d) => d.status === 'active').length
    const underMaintDevices = scopedDevices.filter((d) => d.status === 'under_maintenance').length
    const outOfServiceDevices = scopedDevices.filter((d) => d.status === 'out_of_service').length
    const openTickets = hospitalTickets.filter((t) => OPEN_TICKET_STATUSES.has(t.status)).length
    const closedTickets = hospitalTickets.filter((t) => t.status === 'closed').length
    const resolvedTickets = hospitalTickets.filter((t) => t.status === 'resolved').length
    const criticalRiskDevices = scopedDevices.filter(
      (d) => d.current_risk_level === 'critical',
    ).length
    const qaPassCount = qaRecords.filter((r) => r.status === 'pass').length
    const qaFailCount = qaRecords.filter((r) => r.status === 'fail').length
    const qaPendingCount = qaRecords.filter((r) => r.status === 'pending').length

    // Charts
    const categoryCounts = new Map<string, number>()
    for (const device of scopedDevices) {
      const catLabel = displayDeviceCategory(device.category_name, language)
      categoryCounts.set(catLabel, (categoryCounts.get(catLabel) ?? 0) + 1)
    }
    const devicesByCategory: AnalyticsChartDatum[] = [...categoryCounts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], isEn ? 'en' : 'ar'))
      .map(([label, value], index) => ({
        key: label,
        label,
        value,
        color: CATEGORY_COLORS[index % CATEGORY_COLORS.length],
      }))

    const devicesByStatus = DEVICE_STATUS_ORDER.map((status) => ({
      key: status,
      status,
      label: getDeviceStatusAnalyticsLabel(status, language),
      value: scopedDevices.filter((d) => d.status === status).length,
      color: DEVICE_STATUS_COLORS[status],
    }))

    const ticketsByStatus = TICKET_STATUS_ORDER.map((status) => ({
      key: status,
      status,
      label: displayTicketStatus(status, language),
      value: hospitalTickets.filter((t) => t.status === status).length,
      color: TICKET_STATUS_COLORS[status],
    }))

    const trend = buildTicketTrend(hospitalTickets, dateFrom, dateTo, language)

    const maintenanceTypeMap = new Map<string, { rawName: string; count: number }>()
    for (const record of maintenanceRecords) {
      const rawName = record.maintenance_type.name.trim().toLowerCase()
      const entry = maintenanceTypeMap.get(rawName) ?? { rawName, count: 0 }
      entry.count += 1
      maintenanceTypeMap.set(rawName, entry)
    }
    const maintenanceByType: AnalyticsChartDatum[] = [...maintenanceTypeMap.values()].map(
      ({ rawName, count }, index) => {
        const label = getMaintenanceTypeAnalyticsLabel(rawName, language)
        return {
          key: label,
          label,
          value: count,
          color: rawName === 'preventive' ? '#149978' : rawName === 'corrective' ? '#e6a23c' : CATEGORY_COLORS[(index + 2) % CATEGORY_COLORS.length],
        }
      },
    )

    const devicesByRiskLevel = RISK_LEVEL_ORDER.map((level) => ({
      key: level,
      risk_level: level,
      label: getAnalyticsRiskLabel(level, language),
      value: scopedDevices.filter((d) => (d.current_risk_level ?? 'unassessed') === level).length,
      color: RISK_LEVEL_COLORS[level],
    }))

    const qaByStatus = QA_STATUS_ORDER.map((status) => ({
      key: status,
      status,
      label: displayQAStatus(status, language),
      value: qaRecords.filter((r) => r.status === status).length,
      color: QA_STATUS_COLORS[status],
    }))

    const qaByType = QA_TYPE_ORDER.map((recordType, index) => ({
      key: recordType,
      record_type: recordType,
      label: displayQAType(recordType, language),
      value: qaRecords.filter((r) => r.record_type === recordType).length,
      color: CATEGORY_COLORS[index % CATEGORY_COLORS.length],
    }))

    const stockByPartId = new Map(inventoryItems.map((item) => [item.part.id, item.quantity_on_hand]))
    const consumedMap = new Map<string, AnalyticsPartConsumptionItem>()
    for (const record of maintenanceRecords) {
      for (const usedPart of record.parts) {
        const existing = consumedMap.get(usedPart.part.id) ?? {
          part_id: usedPart.part.id,
          part_name: displayPart(usedPart.part, language),
          part_number: usedPart.part.part_number,
          unit: displayPartUnitLabel(usedPart.part.unit, language),
          consumed_quantity: 0,
          current_stock: stockByPartId.get(usedPart.part.id) ?? null,
          records_count: 0,
        }
        existing.consumed_quantity += usedPart.quantity
        existing.records_count += 1
        consumedMap.set(usedPart.part.id, existing)
      }
    }
    const partsConsumption = [...consumedMap.values()].sort(
      (a, b) => b.consumed_quantity - a.consumed_quantity || a.part_name.localeCompare(b.part_name, isEn ? 'en' : 'ar'),
    )
    const consumedByPartId = new Map(partsConsumption.map((item) => [item.part_id, item]))
    const inventoryByPartId = new Map(inventoryItems.map((item) => [item.part.id, item]))
    const inventoryReportPartIds = new Set([...inventoryByPartId.keys(), ...consumedByPartId.keys()])
    const inventoryReportItems = [...inventoryReportPartIds].map((partId) => {
      const stock = inventoryByPartId.get(partId)
      const consumption = consumedByPartId.get(partId)
      return {
        part_id: partId,
        part_name: stock
          ? displayPart(stock.part, language)
          : consumption?.part_name ?? notSpecified,
        part_number: stock?.part.part_number ?? consumption?.part_number ?? notSpecified,
        unit: stock
          ? displayPartUnitLabel(stock.part.unit, language)
          : consumption?.unit ?? notSpecified,
        consumed_quantity: consumption?.consumed_quantity ?? 0,
        current_stock: stock?.quantity_on_hand ?? null,
        records_count: consumption?.records_count ?? 0,
        stock_status: stock ? displayInventoryStatus(stock.status, language) : notSpecified,
      }
    }).sort(
      (a, b) => b.consumed_quantity - a.consumed_quantity || a.part_name.localeCompare(b.part_name, isEn ? 'en' : 'ar'),
    )
    const riskAssessmentCounts = RISK_LEVEL_ORDER
      .filter((level): level is RiskLevel => level !== 'unassessed')
      .map((level) => ({
        level,
        count: riskAssessments.filter((assessment) => assessment.risk_level === level).length,
      }))

    const kpis = {
      total_devices: scopedDevices.length,
      active_devices: activeDevices,
      under_maintenance_devices: underMaintDevices,
      out_of_service_devices: outOfServiceDevices,
      total_tickets: hospitalTickets.length,
      open_tickets: openTickets,
      closed_tickets: closedTickets,
      resolved_tickets: resolvedTickets,
      overdue_maintenance: overdueSchedules.length,
      maintenance_records: maintenanceRecords.length,
      inventory_items_total: inventoryItems.length,
      inventory_low_stock: inventoryItems.filter((i) => i.status === 'low_stock').length,
      inventory_out_of_stock: inventoryItems.filter((i) => i.status === 'out_of_stock').length,
      risk_assessments: riskAssessments.length,
      critical_risk_devices: criticalRiskDevices,
      qa_records: qaRecords.length,
      qa_pass_count: qaPassCount,
      qa_fail_count: qaFailCount,
    }

    const reports: AnalyticsReportSummary[] = [
      {
        id: 'devices_overview',
        name: isEn ? 'Medical devices status & distribution report' : 'تقرير حالة وتوزيع الأجهزة الطبية',
        category: isEn ? 'Medical devices' : 'الأجهزة الطبية',
        date_range_label: isEn
          ? 'Current hospital status (date filter not applied)'
          : 'الحالة الحالية للمستشفى (لا يطبق عليها فلتر التاريخ)',
        generated_at: generatedAt,
        summary: isEn
          ? `Total ${kpis.total_devices} device(s) (${kpis.active_devices} active, ${kpis.under_maintenance_devices} under maintenance, ${kpis.out_of_service_devices} out of service).`
          : `إجمالي ${kpis.total_devices} جهازًا (${kpis.active_devices} يعمل، ${kpis.under_maintenance_devices} تحت الصيانة، ${kpis.out_of_service_devices} خارج الخدمة).`,
        csv_headers: isEn
          ? ['Device Code', 'Device Name', 'Department', 'Category', 'Status', 'Risk Level']
          : ['رمز الجهاز', 'اسم الجهاز', 'القسم', 'الفئة', 'الحالة', 'مستوى المخاطر'],
        csv_rows: scopedDevices.map((d) => [
          d.device_code,
          displayDeviceName(d.name, language),
          displayDepartmentName(d.department_name, language),
          displayDeviceCategory(d.category_name, language),
          getDeviceStatusAnalyticsLabel(d.status === 'decommissioned' ? 'out_of_service' : d.status, language),
          getAnalyticsRiskLabel(d.current_risk_level ?? 'unassessed', language),
        ]),
        detail_rows: devicesByCategory.map((item) => ({
          id: item.key,
          header: item.label,
          value: isEn ? `${item.value} device(s)` : `${item.value} جهاز`,
        })),
      },
      {
        id: 'tickets_activity',
        name: isEn ? 'Maintenance tickets & status report' : 'تقرير طلبات الصيانة وحالتها',
        category: isEn ? 'Maintenance requests' : 'طلبات الصيانة',
        date_range_label: dateRangeLabel,
        generated_at: generatedAt,
        summary: isEn
          ? `Total ${kpis.total_tickets} ticket(s) (${kpis.open_tickets} open/in progress, ${kpis.resolved_tickets} resolved, ${kpis.closed_tickets} closed).`
          : `إجمالي ${kpis.total_tickets} بلاغًا (${kpis.open_tickets} مفتوح/قيد المعالجة، ${kpis.resolved_tickets} محلول، ${kpis.closed_tickets} مغلق).`,
        csv_headers: isEn
          ? ['Ticket Number', 'Device', 'Department', 'Priority', 'Status', 'Created At']
          : ['رقم البلاغ', 'الجهاز', 'القسم', 'الأولوية', 'الحالة', 'تاريخ الإنشاء'],
        csv_rows: hospitalTickets.map((t) => [
          t.number,
          displayDeviceName(t.device.name, language),
          displayDepartmentName(t.device.department_name, language),
          isEn ? displayTicketPriority(t.priority, language) : t.priority,
          displayTicketStatus(t.status, language),
          t.created_at,
        ]),
        detail_rows: ticketsByStatus.map((item) => ({
          id: item.key,
          header: item.label,
          value: isEn ? `${item.value} ticket(s)` : `${item.value} بلاغ`,
        })),
      },
      {
        id: 'maintenance_operations',
        name: isEn ? 'Preventive & corrective maintenance report' : 'تقرير الصيانة الوقائية والتصحيحية',
        category: isEn ? 'Maintenance management' : 'إدارة الصيانة',
        date_range_label: dateRangeLabel,
        generated_at: generatedAt,
        summary: isEn
          ? `${kpis.maintenance_records} completed maintenance record(s) and ${kpis.overdue_maintenance} overdue schedule(s).`
          : `${kpis.maintenance_records} سجل صيانة منفذ و${kpis.overdue_maintenance} جدول صيانة متأخر.`,
        csv_headers: isEn
          ? ['Entry Type', 'Device', 'Department', 'Maintenance Type', 'Performed By', 'Last Performed At', 'Next Due Date', 'Frequency (days)', 'Work Performed / Status']
          : ['نوع السجل', 'الجهاز', 'القسم', 'نوع الصيانة', 'المنفذ', 'آخر تاريخ تنفيذ', 'موعد الاستحقاق', 'التكرار (أيام)', 'العمل المنفذ / الحالة'],
        csv_rows: [
          ...maintenanceRecords.map((r) => [
            isEn ? 'Completed maintenance' : 'صيانة منفذة',
            displayDeviceName(r.device.name, language),
            displayDepartmentName(r.device.department_name, language),
            getMaintenanceTypeAnalyticsLabel(r.maintenance_type.name, language),
            displayDemoPersonName(r.performed_by.name, language),
            r.performed_at,
            notSpecified,
            notSpecified,
            displayDemoMaintenanceText(r.description, language),
          ]),
          ...overdueSchedules.map((schedule) => [
            isEn ? 'Overdue schedule' : 'جدول متأخر',
            displayDeviceName(schedule.device.name, language),
            displayDepartmentName(schedule.device.department_name, language),
            getMaintenanceTypeAnalyticsLabel(schedule.maintenance_type.name, language),
            notSpecified,
            schedule.last_performed_date ?? notSpecified,
            schedule.next_due_date,
            schedule.frequency_days,
            isEn ? 'Overdue' : 'متأخر',
          ]),
        ],
        detail_rows: [
          ...maintenanceByType.map((item) => ({
            id: item.key,
            header: item.label,
            value: isEn ? `${item.value} record(s)` : `${item.value} سجل`,
          })),
          {
            id: 'overdue',
            header: isEn ? 'Overdue schedules' : 'الجداول المتأخرة',
            value: isEn ? `${kpis.overdue_maintenance} schedule(s)` : `${kpis.overdue_maintenance} جدول`,
          },
        ],
      },
      {
        id: 'inventory_consumption',
        name: isEn ? 'Inventory & spare parts consumption report' : 'تقرير المخزون واستهلاك قطع الغيار',
        category: isEn ? 'Inventory & spare parts' : 'المخزون وقطع الغيار',
        date_range_label: isEn
          ? `Current hospital stock; consumption: ${dateRangeLabel}`
          : `المخزون الحالي بالمستشفى؛ الاستهلاك: ${dateRangeLabel}`,
        generated_at: generatedAt,
        summary: isEn
          ? `${kpis.inventory_items_total} inventory item(s) (${kpis.inventory_low_stock} low stock, ${kpis.inventory_out_of_stock} out of stock), and ${partsConsumption.reduce((s, p) => s + p.consumed_quantity, 0)} unit(s) consumed in the filtered records.`
          : `${kpis.inventory_items_total} صنف مخزون (${kpis.inventory_low_stock} منخفض، ${kpis.inventory_out_of_stock} نافد)، واستهلاك ${partsConsumption.reduce((s, p) => s + p.consumed_quantity, 0)} وحدة في السجلات المفلترة.`,
        csv_headers: isEn
          ? ['Part Name', 'Part Number', 'Consumed Quantity', 'Usage Records', 'Current Stock', 'Unit', 'Stock Status']
          : ['القطعة', 'رقم القطعة', 'الكمية المستهلكة', 'سجلات الاستخدام', 'المخزون الحالي', 'الوحدة', 'حالة المخزون'],
        csv_rows: inventoryReportItems.map((p) => [
          p.part_name,
          p.part_number,
          p.consumed_quantity,
          p.records_count,
          p.current_stock ?? notSpecified,
          p.unit,
          p.stock_status,
        ]),
        detail_rows: inventoryReportItems.map((p) => ({
          id: p.part_id,
          header: `${p.part_name} (${p.part_number})`,
          value: isEn ? `Consumed: ${p.consumed_quantity}` : `استهلاك ${p.consumed_quantity}`,
          extra: [
            p.current_stock !== null
              ? (isEn ? `In stock: ${p.current_stock}` : `المتبقي بالمخزون: ${p.current_stock}`)
              : null,
            p.stock_status !== notSpecified ? p.stock_status : null,
          ].filter(Boolean).join(' · ') || undefined,
        })),
      },
      {
        id: 'risk_profile',
        name: isEn ? 'Device risk assessments report' : 'تقرير تقييمات المخاطر للأجهزة',
        category: isEn ? 'Risk management' : 'إدارة المخاطر',
        date_range_label: dateRangeLabel,
        generated_at: generatedAt,
        summary: isEn
          ? `${kpis.risk_assessments} recorded risk assessment(s) in the selected period; ${kpis.critical_risk_devices} device(s) currently have critical risk.`
          : `${kpis.risk_assessments} تقييم مخاطر مسجل ضمن الفترة المحددة؛ يوجد حاليًا ${kpis.critical_risk_devices} جهاز بمستوى خطورة حرج.`,
        csv_headers: isEn
          ? ['Device', 'Device Code', 'Department', 'Risk Level', 'Assessed By', 'Assessed At', 'Notes']
          : ['الجهاز', 'رمز الجهاز', 'القسم', 'مستوى المخاطر', 'المقيّم', 'تاريخ التقييم', 'ملاحظات'],
        csv_rows: riskAssessments.map((r) => [
          displayDeviceName(r.device.name, language),
          r.device.device_code,
          displayDepartmentName(r.device.department_name, language),
          displayRiskLevel(r.risk_level, language),
          displayDemoPersonName(r.assessed_by.name, language),
          r.assessed_at,
          r.notes ?? notSpecified,
        ]),
        detail_rows: riskAssessmentCounts.map(({ level, count }) => ({
          id: level,
          header: displayRiskLevel(level, language),
          value: isEn ? `${count} assessment(s)` : `${count} تقييم`,
        })),
      },
      {
        id: 'qa_compliance',
        name: isEn ? 'Quality assurance & calibration report' : 'تقرير ضمان الجودة والمعايرة',
        category: isEn ? 'Quality assurance' : 'ضمان الجودة',
        date_range_label: dateRangeLabel,
        generated_at: generatedAt,
        summary: isEn
          ? `${kpis.qa_records} quality check record(s) (${kpis.qa_pass_count} passed, ${kpis.qa_fail_count} failed, ${qaPendingCount} pending).`
          : `${kpis.qa_records} سجل فحص جودة (${kpis.qa_pass_count} ناجح، ${kpis.qa_fail_count} غير ناجح، ${qaPendingCount} قيد الانتظار).`,
        csv_headers: isEn
          ? ['Device', 'Record Type', 'Result', 'Findings', 'Performed By', 'Check Date', 'Next Due Date']
          : ['الجهاز', 'نوع السجل', 'النتيجة', 'الملاحظات والنتائج', 'المنفذ', 'تاريخ الفحص', 'الموعد القادم'],
        csv_rows: qaRecords.map((q) => [
          displayDeviceName(q.device.name, language),
          displayQAType(q.record_type, language),
          displayQAStatus(q.status, language),
          q.findings ?? notSpecified,
          displayDemoPersonName(q.performed_by.name, language),
          q.performed_at,
          q.next_due_date ?? notSpecified,
        ]),
        detail_rows: qaByStatus.map((item) => ({
          id: item.key,
          header: item.label,
          value: isEn ? `${item.value} record(s)` : `${item.value} سجل`,
        })),
      },
    ]

    return {
      hospital_id: caller.hospital_id,
      hospital_name: displayHospitalName(caller.hospital_name, language),
      generated_at: generatedAt,
      applied_filters: {
        date_preset: filters.date_preset ?? 'all',
        date_from: dateFrom,
        date_to: dateTo,
        date_range_label: dateRangeLabel,
        department_id: selectedDepartmentId,
      },
      departments,
      kpis,
      devices_by_category: devicesByCategory,
      devices_by_status: devicesByStatus,
      tickets_by_status: ticketsByStatus,
      tickets_trend: trend.points,
      tickets_trend_granularity: trend.granularity,
      maintenance_by_type: maintenanceByType,
      devices_by_risk_level: devicesByRiskLevel,
      qa_by_status: qaByStatus,
      qa_by_type: qaByType,
      parts_consumption: partsConsumption,
      reports,
    }
  }
}

export function createAnalyticsService(
  dependencies: AnalyticsDependencies = {},
): AnalyticsService {
  return new AnalyticsAggregator(dependencies)
}

export const analyticsService = createAnalyticsService()

export type {
  AnalyticsCallerContext, AnalyticsChartDatum, AnalyticsDatePreset, AnalyticsDepartmentOption, AnalyticsFilters,
  AnalyticsKpis, AnalyticsPartConsumptionItem, AnalyticsReportId, AnalyticsReportRow, AnalyticsReportSummary,
  AnalyticsService, AnalyticsSnapshot, AnalyticsTrendPoint,
} from '../types/analytics.types'
