import type { UserRole } from './auth.types'

/**
 * Supported attachment parent entities.
 * QA and Risk Management are intentionally excluded because no backend attachment contract exists for them.
 */
export type AttachmentParentType = 'ticket' | 'device' | 'maintenance_record'

export type AttachmentMimeType = 'application/pdf' | 'image/jpeg' | 'image/png'

export const TICKET_ATTACHMENT_MAX_COUNT = 3
/** Backend limits for ticket images. */
export const TICKET_ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024
export const TICKET_ATTACHMENT_MIME_TYPES = ['image/jpeg', 'image/png'] as const

export const ENTITY_ATTACHMENT_MAX_COUNT = 20
export const ENTITY_ATTACHMENT_MIME_TYPES = ['application/pdf', 'image/jpeg', 'image/png'] as const
/**
 * Backend file-size limit for device and maintenance-record attachments is not specified
 * in the inspected repository contract; intentionally left null so no arbitrary limit is invented.
 */
export const ENTITY_ATTACHMENT_MAX_BYTES: number | null = null

export interface AttachmentPersonRef {
  id: string | null
  name: string
  role: string
}

export interface AttachmentRecord {
  id: string
  parent_type: AttachmentParentType
  parent_id: string
  parent_label: string
  parent_secondary_label: string | null
  parent_path: string
  organization_id: string
  hospital_id: string
  file_name: string
  mime_type: string
  file_size_bytes: number | null
  file_url: string
  uploaded_by: AttachmentPersonRef
  created_at: string
  can_delete: boolean
}

export interface AttachmentParentOption {
  parent_type: AttachmentParentType
  parent_id: string
  label: string
  secondary_label: string | null
  hospital_id: string
  current_count: number
  max_count: number
  can_upload: boolean
  allowed_mime_types: readonly string[]
  max_file_size_bytes: number | null
}

export interface AttachmentUploadInput {
  parent_type: AttachmentParentType
  parent_id: string
  file: File
}

export interface AttachmentListFilters {
  parent_type?: AttachmentParentType | 'all'
  parent_id?: string
  mime_type?: string
  q?: string
  page?: number
  page_size?: number
}

export interface AttachmentListPage {
  items: AttachmentRecord[]
  total: number
  page: number
  page_size: number
}

/** The signed-in user, for showing or hiding actions. The backend takes identity and scope from the token. */
export interface AttachmentCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  department_id: string | null
  role: UserRole
}

export interface AttachmentService {
  listAttachments(
    filters: AttachmentListFilters,
    caller: AttachmentCallerContext,
  ): Promise<AttachmentListPage>
  listParentOptions(
    parentType: AttachmentParentType,
    caller: AttachmentCallerContext,
  ): Promise<AttachmentParentOption[]>
  uploadAttachment(
    input: AttachmentUploadInput,
    caller: AttachmentCallerContext,
  ): Promise<AttachmentRecord>
  getAttachmentBlob(
    attachmentId: string,
    parentType: AttachmentParentType,
    caller: AttachmentCallerContext,
  ): Promise<Blob>
  deleteAttachment(
    attachmentId: string,
    caller: AttachmentCallerContext,
  ): Promise<void>
}
