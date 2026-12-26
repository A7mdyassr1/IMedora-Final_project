import type {
  AttachmentCallerContext, AttachmentParentOption, AttachmentParentType, AttachmentPersonRef, AttachmentRecord,
  AttachmentService,
} from '../types/attachment.types'
import {
  ENTITY_ATTACHMENT_MAX_BYTES, ENTITY_ATTACHMENT_MAX_COUNT, ENTITY_ATTACHMENT_MIME_TYPES, TICKET_ATTACHMENT_MAX_BYTES,
  TICKET_ATTACHMENT_MAX_COUNT, TICKET_ATTACHMENT_MIME_TYPES,
} from '../types/attachment.types'
import type { DeviceResponse } from '../types/device.types'
import type { MaintenanceRecordResponse } from '../types/maintenance.types'
import type { Ticket } from '../types/ticket.types'
import { canReadMaintenance } from '../utils/maintenancePermissions'
import { hasPermission } from '../utils/permissions'
import { apiBlob, apiGet, apiGetAll, apiSend, apiUpload, mapLimited } from './apiClient'
import { emitDomainEvent } from './domainEvents'

interface ApiAttachment {
  id: string
  file_name: string | null
  mime_type: string | null
  file_size_bytes: number | null
  file_url: string
  uploaded_by: AttachmentPersonRef
  created_at: string
}

/** What an attachment belongs to. `canWrite` only shows or hides buttons: the backend decides. */
interface Parent {
  type: AttachmentParentType
  id: string
  hospitalId: string
  label: string
  detail: string | null
  optionLabel: string
  optionDetail: string | null
  path: string
  canWrite: boolean
  canDelete: boolean
}

const COLLECTION: Record<AttachmentParentType, string> = {
  ticket: 'tickets', device: 'devices', maintenance_record: 'maintenance-records',
}
const filesPath = (type: AttachmentParentType, id: string) => `/${COLLECTION[type]}/${encodeURIComponent(id)}/attachments`
const listFiles = (parent: Parent) => apiGet<ApiAttachment[]>(filesPath(parent.type, parent.id))

function deviceParent(device: DeviceResponse, caller: AttachmentCallerContext): Parent {
  const canWrite = !device.is_archived && hasPermission(caller.role, 'manage_devices')
  return {
    type: 'device', id: device.id, hospitalId: device.hospital_id, label: device.name,
    detail: `${device.device_code} · ${device.department_name}`,
    optionLabel: `${device.name} (${device.device_code})`,
    optionDetail: `${device.hospital_name} · ${device.department_name}`,
    path: `/devices/${encodeURIComponent(device.id)}`, canWrite, canDelete: canWrite,
  }
}

function recordParent(record: MaintenanceRecordResponse, caller: AttachmentCallerContext): Parent {
  const canWrite = caller.role === 'admin' || caller.role === 'biomedical_engineer' ||
    (caller.role === 'technician' && record.performed_by.id === caller.user_id)
  const label = `${record.device.name} — ${record.maintenance_type.name}`
  return {
    type: 'maintenance_record', id: record.id, hospitalId: record.hospital_id, label,
    detail: `${record.device.device_code} · ${record.performed_by.name}`,
    optionLabel: label,
    optionDetail: `${record.device.device_code} · ${record.performed_at.slice(0, 10)}`,
    path: '/maintenance/records', canWrite, canDelete: canWrite,
  }
}

function ticketParent(ticket: Ticket, caller: AttachmentCallerContext): Parent {
  const label = `${ticket.number} — ${ticket.device.name}`
  return {
    type: 'ticket', id: ticket.id, hospitalId: ticket.hospital_id, label,
    detail: ticket.device.device_code, optionLabel: label, optionDetail: ticket.device.device_code,
    path: `/tickets/${encodeURIComponent(ticket.id)}`,
    canWrite: !ticket.is_deleted && !['closed', 'cancelled'].includes(ticket.status) &&
      (caller.role !== 'department_user' || caller.department_id !== null) &&
      (caller.role === 'admin' ||
        (caller.role === 'biomedical_engineer' && caller.hospital_id === ticket.hospital_id) ||
        ticket.reported_by.id === caller.user_id ||
        ticket.assignees.some((person) => person.id === caller.user_id)),
    canDelete: false,
  }
}

async function getParent(type: AttachmentParentType, id: string, caller: AttachmentCallerContext): Promise<Parent> {
  const path = `/${COLLECTION[type]}/${encodeURIComponent(id)}`
  if (type === 'device') return deviceParent(await apiGet(path), caller)
  if (type === 'maintenance_record') return recordParent(await apiGet(path), caller)
  return ticketParent(await apiGet(path), caller)
}

async function listParents(type: AttachmentParentType, caller: AttachmentCallerContext): Promise<Parent[]> {
  if (type === 'maintenance_record' && !canReadMaintenance(caller.role)) return []
  const params = { hospital_id: caller.hospital_id }
  if (type === 'device') {
    return (await apiGetAll<DeviceResponse>('/devices', params)).map((item) => deviceParent(item, caller))
  }
  if (type === 'maintenance_record') {
    return (await apiGetAll<MaintenanceRecordResponse>('/maintenance-records', params)).map((item) => recordParent(item, caller))
  }
  return (await apiGetAll<Ticket>('/tickets', params)).map((item) => ticketParent(item, caller))
}

function toRecord(item: ApiAttachment, parent: Parent, caller: AttachmentCallerContext): AttachmentRecord {
  return {
    id: item.id,
    parent_type: parent.type,
    parent_id: parent.id,
    parent_label: parent.label,
    parent_secondary_label: parent.detail,
    parent_path: parent.path,
    organization_id: caller.organization_id,
    hospital_id: parent.hospitalId,
    file_name: item.file_name ?? 'attachment',
    mime_type: item.mime_type ?? 'application/octet-stream',
    file_size_bytes: item.file_size_bytes,
    file_url: item.file_url,
    uploaded_by: item.uploaded_by,
    created_at: item.created_at,
    can_delete: parent.canDelete,
  }
}

/** The API lists files per parent only, so the overview asks each visible parent (6 at a time). */
const PARALLEL_PARENTS = 6

export const attachmentService: AttachmentService = {
  async listAttachments(filters, caller) {
    const page = filters.page ?? 1
    const page_size = filters.page_size ?? 20
    const type = filters.parent_type ?? 'all'
    const parents = filters.parent_id && type !== 'all'
      ? [await getParent(type, filters.parent_id, caller)]
      : (await Promise.all((type === 'all' ? ['device', 'maintenance_record', 'ticket'] as const : [type])
          .map((item) => listParents(item, caller)))).flat()
            .filter((parent) => !filters.parent_id || parent.id === filters.parent_id)
    const records = (await mapLimited(parents, PARALLEL_PARENTS, async (parent) =>
      (await listFiles(parent)).map((item) => toRecord(item, parent, caller)))).flat()

    const term = filters.q?.trim().toLocaleLowerCase() ?? ''
    const matching = records
      .filter((item) =>
        (!filters.mime_type || filters.mime_type === 'all' || item.mime_type === filters.mime_type) &&
        (!term || `${item.file_name} ${item.parent_label} ${item.parent_secondary_label ?? ''} ${item.uploaded_by.name}`
          .toLocaleLowerCase().includes(term)))
      .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || a.id.localeCompare(b.id))
    return { items: matching.slice((page - 1) * page_size, page * page_size), total: matching.length, page, page_size }
  },

  async listParentOptions(parentType, caller) {
    const isTicket = parentType === 'ticket'
    return mapLimited(await listParents(parentType, caller), PARALLEL_PARENTS, async (parent): Promise<AttachmentParentOption> => ({
      parent_type: parentType,
      parent_id: parent.id,
      label: parent.optionLabel,
      secondary_label: parent.optionDetail,
      hospital_id: parent.hospitalId,
      current_count: (await listFiles(parent)).length,
      max_count: isTicket ? TICKET_ATTACHMENT_MAX_COUNT : ENTITY_ATTACHMENT_MAX_COUNT,
      can_upload: parent.canWrite,
      allowed_mime_types: isTicket ? TICKET_ATTACHMENT_MIME_TYPES : ENTITY_ATTACHMENT_MIME_TYPES,
      max_file_size_bytes: isTicket ? TICKET_ATTACHMENT_MAX_BYTES : ENTITY_ATTACHMENT_MAX_BYTES,
    }))
  },

  async uploadAttachment(input, caller) {
    const parent = await getParent(input.parent_type, input.parent_id, caller)
    const uploaded = await apiUpload<ApiAttachment>(filesPath(input.parent_type, input.parent_id), input.file)
    emitDomainEvent('attachments')
    return toRecord(uploaded, parent, caller)
  },

  getAttachmentBlob: (attachmentId) => apiBlob(`/attachments/${encodeURIComponent(attachmentId)}`),

  async deleteAttachment(attachmentId) {
    await apiSend<void>('DELETE', `/attachments/${encodeURIComponent(attachmentId)}`)
    emitDomainEvent('attachments')
  },
}
export type {
  AttachmentCallerContext, AttachmentListFilters, AttachmentListPage, AttachmentMimeType, AttachmentParentOption,
  AttachmentParentType, AttachmentPersonRef, AttachmentRecord, AttachmentService, AttachmentUploadInput,
} from '../types/attachment.types'
