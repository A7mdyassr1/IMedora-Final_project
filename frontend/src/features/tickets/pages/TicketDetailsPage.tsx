import LoadingState from '../../../components/ui/loading-state'
import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, CalendarDays, ClipboardList, Clock3, Download, ImagePlus, Paperclip, Plus, RotateCw, UserMinus, UserPlus, UserRound, UserRoundCheck, Wrench } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'

import PageHeader from '../../../components/layout/PageHeader'
import { useAuth } from '../../auth/context/AuthContext'
import { useTicket } from '../hooks/useTicket'
import type { TicketPriority, TicketStatus, TicketTimelineItem, TicketTimelineKind, TicketCallerContext, TicketPersonRef } from '../../../types/ticket.types'
import type { MaintenanceCallerContext, MaintenanceRecordResponse } from '../../../types/maintenance.types'
import { referenceService } from '../../../services/reference.service'
import { ticketService } from '../../../services/ticket.service'
import { maintenanceService } from '../../../services/maintenance.service'
import TicketMaintenanceRecordModal from '../components/TicketMaintenanceRecordModal'
import { CoverageCard } from '../../contracts/components/Coverage'
import { canReadMaintenance } from '../../../utils/maintenancePermissions'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import type { Language } from '../../../locales/translations'
import {
  displayDemoMaintenanceText,
  displayDemoPersonName,
  displayDemoTicketText,
  displayDepartmentName,
  displayDeviceName,
  displayHospitalName,
  displayMaintenanceType,
  displayRoleLabel,
  displayTicketCategory,
  displayTicketPriority,
  displayTicketStatus,
  displayTicketTimelineMessage,
  formatLocalizedFileSize,
} from '../../../locales/displayLabels'

const statusColors: Record<TicketStatus, string> = {
  open: 'bg-sky-100 text-sky-800', assigned: 'bg-emerald-100 text-emerald-800', in_progress: 'bg-amber-100 text-amber-900',
  waiting_for_parts: 'bg-orange-100 text-orange-900', resolved: 'bg-green-100 text-green-800', closed: 'bg-slate-100 text-slate-700', cancelled: 'bg-rose-100 text-rose-800',
}
const priorityColors: Record<TicketPriority, string> = {
  low: 'bg-sky-50 text-sky-800 ring-sky-200', medium: 'bg-violet-50 text-violet-800 ring-violet-200',
  high: 'bg-amber-50 text-amber-900 ring-amber-200', critical: 'bg-rose-50 text-rose-800 ring-rose-200',
}

function getTimelineEventLabel(kind: TicketTimelineKind, language: Language): string {
  const ar: Record<TicketTimelineKind, string> = {
    created: 'إنشاء البلاغ', assigned: 'إسناد البلاغ', unassigned: 'إلغاء الإسناد', work_performed: 'تنفيذ عمل',
    status_changed: 'تغيير الحالة', priority_changed: 'تغيير الأولوية', deleted: 'حذف البلاغ',
  }
  const en: Record<TicketTimelineKind, string> = {
    created: 'Ticket created', assigned: 'Ticket assigned', unassigned: 'Ticket unassigned', work_performed: 'Work performed',
    status_changed: 'Status changed', priority_changed: 'Priority changed', deleted: 'Ticket deleted',
  }
  return language === 'en' ? en[kind] : ar[kind]
}

function formatDate(value: string | null, language: Language, withTime = false) {
  if (!value) return language === 'en' ? 'Not available' : 'غير متوفر'
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return language === 'en' ? 'Not available' : 'غير متوفر'
  return new Intl.DateTimeFormat(getLanguageLocale(language), {
    day: 'numeric', month: 'long', year: 'numeric', ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}),
  }).format(date)
}

function Panel({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) {
  return <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
    <h2 className="mb-4 flex items-center gap-2 border-b border-slate-100 pb-3 text-base font-extrabold text-[#173b50]">{icon}{title}</h2>
    {children}
  </section>
}

function Field({ label, children, dir }: { label: string; children: React.ReactNode; dir?: 'ltr' | 'rtl' }) {
  return <div className="min-w-0"><dt className="text-xs font-semibold text-slate-500">{label}</dt><dd dir={dir} className="mt-1 break-words text-sm font-bold leading-6 text-slate-800">{children}</dd></div>
}

function Person({ name, role, language }: { name: string; role: string; language: Language }) {
  const displayName = displayDemoPersonName(name, language)
  return <div className="flex min-w-0 items-start gap-3 rounded-xl border border-slate-100 bg-slate-50/70 p-3">
    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[#e2f2ec] text-[#0e7560]"><UserRound size={18} aria-hidden="true" /></span>
    <div className="min-w-0"><p className="break-words text-sm font-bold text-slate-800">{displayName}</p><p className="mt-0.5 text-xs text-slate-500">{displayRoleLabel(role, language)}</p></div>
  </div>
}

export default function TicketDetailsPage() {
  const { ticketId } = useParams()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const caller = useMemo<TicketCallerContext | null>(() => user ? ({
    user_id: user.id, full_name: user.full_name, organization_id: user.organization_id,
    hospital_id: user.hospital_id, department_id: user.department_id, role: user.role,
  }) : null, [user])
  const maintenanceCaller = useMemo<MaintenanceCallerContext | null>(() => caller ? ({
    user_id: caller.user_id,
    full_name: caller.full_name,
    organization_id: caller.organization_id,
    hospital_id: caller.hospital_id,
    role: caller.role,
  }) : null, [caller])
  const { ticket, loading, error, retry, updateTicket } = useTicket(ticketId, caller)
  const [staffResult, setStaffResult] = useState<{ key: string; staff: TicketPersonRef[]; error: boolean } | null>(null)
  const [staffRetryKey, setStaffRetryKey] = useState(0)
  const [selectedStaffId, setSelectedStaffId] = useState('')
  const [assignmentBusy, setAssignmentBusy] = useState<string | null>(null)
  const [assignmentFeedback, setAssignmentFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)
  const [workflowBusy, setWorkflowBusy] = useState(false)
  const [workflowFeedback, setWorkflowFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)
  const [linkedRecordsResult, setLinkedRecordsResult] = useState<{ key: string; records: MaintenanceRecordResponse[]; error: boolean } | null>(null)
  const [linkedRecordsRetryKey, setLinkedRecordsRetryKey] = useState(0)
  const [maintenanceModalOpen, setMaintenanceModalOpen] = useState(false)
  const [maintenanceFeedback, setMaintenanceFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)
  const [attachmentBusy, setAttachmentBusy] = useState(false)
  const [attachmentFeedback, setAttachmentFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null)
  const [selectedPriorityState, setSelectedPriorityState] = useState<{ key: string; value: TicketPriority | '' } | null>(null)
  const assignmentTicketId = ticket?.id
  const assignmentTicketStatus = ticket?.status
  const selectedPriorityKey = `${ticket?.id ?? ''}:${ticket?.priority ?? ''}`
  const selectedPriority = selectedPriorityState?.key === selectedPriorityKey ? selectedPriorityState.value : ticket?.priority ?? ''
  const linkedRecordsEnabled = Boolean(assignmentTicketId && maintenanceCaller && canReadMaintenance(maintenanceCaller.role))
  const linkedRecordsKey = `${assignmentTicketId ?? ''}:${maintenanceCaller?.user_id ?? ''}:${maintenanceCaller?.role ?? ''}:${linkedRecordsRetryKey}`
  const linkedRecords = linkedRecordsEnabled && linkedRecordsResult?.key === linkedRecordsKey ? linkedRecordsResult.records : []
  const linkedRecordsLoading = linkedRecordsEnabled && linkedRecordsResult?.key !== linkedRecordsKey
  const linkedRecordsError = linkedRecordsEnabled && linkedRecordsResult?.key === linkedRecordsKey && linkedRecordsResult.error
  const staffEnabled = Boolean(assignmentTicketId && caller && ['admin', 'biomedical_engineer', 'technician'].includes(caller.role) &&
    !['resolved', 'closed', 'cancelled'].includes(assignmentTicketStatus ?? '') &&
    (caller.role !== 'technician' || ['open', 'assigned'].includes(assignmentTicketStatus ?? '')))
  const staffRequestKey = `${assignmentTicketId ?? ''}:${assignmentTicketStatus ?? ''}:${caller?.user_id ?? ''}:${caller?.role ?? ''}:${staffRetryKey}`
  const assignableStaff = staffEnabled && staffResult?.key === staffRequestKey ? staffResult.staff : []
  const staffLoading = staffEnabled && staffResult?.key !== staffRequestKey
  const staffError = staffEnabled && staffResult?.key === staffRequestKey && staffResult.error
  const ticketHospitalId = ticket?.hospital_id
  const [otherHospital, setOtherHospital] = useState<{ id: string; name: string } | null>(null)
  useEffect(() => {
    if (!ticketHospitalId || ticketHospitalId === user?.hospital_id) return
    let active = true
    referenceService.hospitals()
      .then((items) => { if (active) setOtherHospital(items.find((item) => item.id === ticketHospitalId) ?? null) })
      .catch(() => undefined) // only the hospital's name is missing then
    return () => { active = false }
  }, [ticketHospitalId, user?.hospital_id])
  const hospitalName = !ticketHospitalId ? undefined
    : ticketHospitalId === user?.hospital_id ? user.hospital_name
      : otherHospital?.id === ticketHospitalId ? otherHospital.name : undefined
  const canManageAssignments = Boolean(ticket && ['admin', 'biomedical_engineer'].includes(user?.role ?? '') && !['resolved', 'closed', 'cancelled'].includes(ticket.status))
  const canSelfAssign = Boolean(ticket && user?.role === 'technician' && ['open', 'assigned'].includes(ticket.status) && !ticket.assignees.some((person) => person.id === user.id))
  const canSelfUnassign = Boolean(ticket && user?.role === 'technician' && !['resolved', 'closed', 'cancelled'].includes(ticket.status) && ticket.assignees.some((person) => person.id === user.id))
  const cannotRemoveFinalAssignee = Boolean(ticket && ticket.assignees.length === 1 && ['in_progress', 'waiting_for_parts'].includes(ticket.status))
  const unassignedStaff = assignableStaff.filter((person) => !ticket?.assignees.some((assignee) => assignee.id === person.id))
  const isManager = Boolean(user && ['admin', 'biomedical_engineer'].includes(user.role))
  const isActiveAssignee = Boolean(ticket && user && ['technician', 'biomedical_engineer'].includes(user.role) &&
    ticket.hospital_id === user.hospital_id && ticket.assignees.some((assignee) => assignee.id === user.id))
  const canCancelAsReporter = Boolean(ticket && user && ticket.status === 'open' && ticket.assignees.length === 0 && ticket.reported_by.id === user.id)
  const statusActions: TicketStatus[] = ticket ? (({
    open: isManager || canCancelAsReporter ? ['cancelled'] : [],
    assigned: [...(isManager || isActiveAssignee ? ['in_progress' as const] : []), ...(isManager ? ['cancelled' as const] : [])],
    in_progress: [...(isManager || isActiveAssignee ? ['waiting_for_parts' as const, 'resolved' as const] : []), ...(isManager ? ['cancelled' as const] : [])],
    waiting_for_parts: [...(isManager || isActiveAssignee ? ['in_progress' as const, 'resolved' as const] : []), ...(isManager ? ['cancelled' as const] : [])],
    resolved: isManager && ticket.assignees.length ? ['closed', 'in_progress'] : isManager ? ['closed'] : [],
    closed: [], cancelled: [],
  }) as Record<TicketStatus, TicketStatus[]>)[ticket.status] : []
  const canEditPriority = Boolean(ticket && isManager && !['closed', 'cancelled'].includes(ticket.status))
  const canCreateLinkedRecord = Boolean(ticket && maintenanceCaller && !ticket.is_deleted && !['closed', 'cancelled'].includes(ticket.status) && (
    user?.role === 'admin' ||
    (user?.role === 'biomedical_engineer' && ticket.hospital_id === user.hospital_id) ||
    (user?.role === 'technician' && ticket.hospital_id === user.hospital_id && ticket.assignees.some((person) => person.id === user.id))
  ))
  const hasLinkedMaintenance = linkedRecords.some((record) => record.ticket_id === ticket?.id && record.device.id === ticket?.device.id)
  const canUploadTicketAttachment = Boolean(ticket && caller && (caller.role !== 'department_user' || caller.department_id) && !ticket.is_deleted && !['closed', 'cancelled'].includes(ticket.status) && ticket.attachments.length < 3 && (
    caller.role === 'admin' ||
    (caller.role === 'biomedical_engineer' && caller.hospital_id === ticket.hospital_id) ||
    ticket.reported_by.id === caller.user_id ||
    ticket.assignees.some((assignee) => assignee.id === caller.user_id)
  ))
  const createRecordUnavailableReason = !ticket ? '' : ticket.is_deleted
    ? text('لا يمكن إنشاء سجل صيانة لبلاغ محذوف.', 'Cannot create a maintenance record for a deleted ticket.')
    : ['closed', 'cancelled'].includes(ticket.status)
      ? text('لا يمكن إنشاء سجل صيانة لبلاغ مغلق أو ملغي.', 'Cannot create a maintenance record for a closed or cancelled ticket.')
      : user?.role === 'technician' && (ticket.hospital_id !== user.hospital_id || !ticket.assignees.some((person) => person.id === user.id))
        ? text('يمكن للفني تسجيل العمل على البلاغات المسندة إليه فقط.', 'Technicians can only log work on tickets assigned to them.')
        : user?.role === 'biomedical_engineer' && ticket.hospital_id !== user.hospital_id
          ? text('يمكن للمهندس تسجيل العمل على بلاغات مستشفاه فقط.', 'Engineers can only log work on tickets in their hospital.')
          : !['admin', 'biomedical_engineer', 'technician'].includes(user?.role ?? '')
            ? text('إنشاء سجل صيانة متاح للفنيين والمهندسين ومديري النظام فقط.', 'Creating a maintenance record is available only to technicians, engineers, and system administrators.')
            : ''

  useEffect(() => {
    if (!linkedRecordsEnabled || !assignmentTicketId || !maintenanceCaller) return
    let active = true
    maintenanceService.listRecords({ ticket_id: assignmentTicketId, page: 1, page_size: 100 }, maintenanceCaller)
      .then((page) => { if (active) setLinkedRecordsResult({ key: linkedRecordsKey, records: page.items, error: false }) })
      .catch(() => { if (active) setLinkedRecordsResult({ key: linkedRecordsKey, records: [], error: true }) })
    return () => { active = false }
  }, [linkedRecordsEnabled, assignmentTicketId, maintenanceCaller, linkedRecordsKey])

  async function changeStatus(status: TicketStatus) {
    if (!ticket || !caller || workflowBusy) return
    if (status === 'resolved' && !hasLinkedMaintenance) {
      setWorkflowFeedback({
        type: 'error',
        message: text('لا يمكن حل البلاغ قبل ربط سجل صيانة به.', 'Cannot resolve the ticket before linking a maintenance record.'),
      })
      return
    }
    const targetStatusLabel = displayTicketStatus(status, language)
    if (['closed', 'cancelled'].includes(status) && !window.confirm(text(`هل تريد تغيير حالة البلاغ إلى «${targetStatusLabel}»؟`, `Change ticket status to "${targetStatusLabel}"?`))) return
    setWorkflowBusy(true)
    setWorkflowFeedback(null)
    try {
      const updated = await ticketService.changeStatus(ticket.id, status, caller)
      updateTicket(updated)
      setWorkflowFeedback({
        type: 'success',
        message: text(`تم تغيير حالة البلاغ إلى ${displayTicketStatus(updated.status, language)} بنجاح.`, `Ticket status updated to ${displayTicketStatus(updated.status, language)} successfully.`),
      })
    } catch (error) {
      const message = error instanceof Error && error.message.includes('سجل صيانة')
        ? (language === 'en' ? 'Cannot resolve the ticket before linking a maintenance record.' : error.message)
        : text('تعذر تغيير حالة البلاغ. تحقق من الصلاحية وحالة البلاغ ثم أعد المحاولة.', 'Could not update ticket status. Check your permissions and ticket state, then try again.')
      setWorkflowFeedback({ type: 'error', message })
    } finally {
      setWorkflowBusy(false)
    }
  }

  async function updatePriority() {
    if (!ticket || !caller || !selectedPriority || selectedPriority === ticket.priority || workflowBusy) return
    setWorkflowBusy(true)
    setWorkflowFeedback(null)
    try {
      updateTicket(await ticketService.updatePriority(ticket.id, selectedPriority, caller))
      setWorkflowFeedback({ type: 'success', message: text('تم تحديث أولوية البلاغ بنجاح.', 'Ticket priority updated successfully.') })
    } catch {
      setWorkflowFeedback({ type: 'error', message: text('تعذر تحديث الأولوية. تحقق من الصلاحية وحالة البلاغ ثم أعد المحاولة.', 'Could not update priority. Check your permissions and ticket state, then try again.') })
    } finally {
      setWorkflowBusy(false)
    }
  }

  function onMaintenanceRecordCreated() {
    setMaintenanceFeedback({ type: 'success', message: text('تم إنشاء سجل الصيانة وربطه بالبلاغ بنجاح.', 'Maintenance record created and linked to the ticket successfully.') })
    setMaintenanceModalOpen(false)
    setLinkedRecordsRetryKey((key) => key + 1)
    retry()
  }

  async function uploadTicketAttachments(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? [])
    event.currentTarget.value = ''
    if (!ticket || !caller || !files.length || attachmentBusy) return
    if (ticket.attachments.length + files.length > 3) {
      setAttachmentFeedback({ type: 'error', message: text('يمكن إرفاق ٣ صور كحد أقصى للبلاغ.', 'You can attach up to 3 images per ticket.') })
      return
    }
    if (files.some((file) => !['image/jpeg', 'image/png'].includes(file.type))) {
      setAttachmentFeedback({ type: 'error', message: text('يسمح بإرفاق صور JPEG أو PNG فقط.', 'Only JPEG and PNG images are allowed.') })
      return
    }
    if (files.some((file) => file.size > 5 * 1024 * 1024)) {
      setAttachmentFeedback({ type: 'error', message: text('يجب ألا يتجاوز حجم الصورة الواحدة ٥ ميغابايت.', 'Each image must not exceed 5 MB.') })
      return
    }

    setAttachmentBusy(true)
    setAttachmentFeedback(null)
    try {
      for (const file of files) await ticketService.uploadAttachment(ticket.id, file, caller)
      updateTicket(await ticketService.getTicket(ticket.id, caller))
      setAttachmentFeedback({ type: 'success', message: text('تمت إضافة الصور إلى البلاغ بنجاح.', 'Images added to the ticket successfully.') })
    } catch (error) {
      try { updateTicket(await ticketService.getTicket(ticket.id, caller)) } catch {}
      const message = error instanceof Error ? error.message : ''
      const localizedMessage = message.includes('5 MB')
        ? text('يجب ألا يتجاوز حجم الصورة الواحدة ٥ ميغابايت.', 'Each image must not exceed 5 MB.')
        : message.includes('at most 3')
          ? text('يمكن إرفاق ٣ صور كحد أقصى للبلاغ.', 'You can attach up to 3 images per ticket.')
          : message.includes('Only JPEG and PNG')
            ? text('يسمح بإرفاق صور JPEG أو PNG فقط.', 'Only JPEG and PNG images are allowed.')
            : text('تعذر رفع الصور. تحقق من الصلاحية وحالة البلاغ ثم حاول مجددًا.', 'Could not upload images. Check permissions and ticket state, then try again.')
      setAttachmentFeedback({ type: 'error', message: localizedMessage })
    } finally {
      setAttachmentBusy(false)
    }
  }

  async function openTicketAttachment(attachmentId: string) {
    if (!caller) return
    const viewer = window.open('about:blank', '_blank')
    if (!viewer) {
      setAttachmentFeedback({ type: 'error', message: text('اسمح بفتح نافذة جديدة لعرض الصورة.', 'Allow pop-ups to view the image.') })
      return
    }
    viewer.opener = null
    try {
      const blob = await ticketService.getAttachmentBlob(attachmentId, caller)
      const url = URL.createObjectURL(blob)
      viewer.location.href = url
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch {
      viewer.close()
      setAttachmentFeedback({ type: 'error', message: text('تعذر فتح الصورة أو لا تملك صلاحية عرضها.', 'Could not open image or you do not have permission to view it.') })
    }
  }

  // The backend timeline already includes the work of linked maintenance records.
  const timelineItems: TicketTimelineItem[] = ticket?.timeline ?? []

  useEffect(() => {
    if (!staffEnabled || !assignmentTicketId || !caller) return
    let active = true
    ticketService.listAssignableStaff(assignmentTicketId, caller)
      .then((staff) => {
        if (active) setStaffResult({ key: staffRequestKey, staff, error: false })
      })
      .catch(() => {
        if (active) setStaffResult({ key: staffRequestKey, staff: [], error: true })
      })
    return () => { active = false }
  }, [staffEnabled, assignmentTicketId, caller, staffRequestKey])

  async function assignStaff(assigneeId: string) {
    if (!ticket || !caller || !assigneeId || assignmentBusy) return
    setAssignmentBusy(assigneeId)
    setAssignmentFeedback(null)
    try {
      const updated = await ticketService.assignTicket(ticket.id, assigneeId, caller)
      updateTicket(updated)
      setSelectedStaffId('')
      setAssignmentFeedback({ type: 'success', message: text('تم إسناد البلاغ بنجاح.', 'Ticket assigned successfully.') })
    } catch {
      setAssignmentFeedback({ type: 'error', message: text('تعذر إسناد البلاغ. تحقق من صلاحيتك وحالة البلاغ ثم أعد المحاولة.', 'Could not assign ticket. Check your permissions and ticket state, then try again.') })
    } finally {
      setAssignmentBusy(null)
    }
  }

  async function removeAssignment(assignee: TicketPersonRef) {
    if (!ticket || !caller || !assignee.id || assignmentBusy) return
    const assigneeDisplayName = displayDemoPersonName(assignee.name, language)
    if (!window.confirm(text(`هل تريد إزالة إسناد ${assigneeDisplayName} من هذا البلاغ؟`, `Remove ${assigneeDisplayName} from this ticket?`))) return
    setAssignmentBusy(assignee.id)
    setAssignmentFeedback(null)
    try {
      const updated = await ticketService.unassignTicket(ticket.id, assignee.id, caller)
      updateTicket(updated)
      setAssignmentFeedback({
        type: 'success',
        message: updated.status === 'open'
          ? text('تم إلغاء الإسناد الأخير وإعادة البلاغ إلى حالة مفتوح.', 'Final assignee removed and ticket returned to open status.')
          : text('تمت إزالة الإسناد بنجاح.', 'Assignment removed successfully.'),
      })
    } catch {
      setAssignmentFeedback({ type: 'error', message: text('تعذر إزالة الإسناد. تحقق من صلاحيتك وحالة البلاغ ثم أعد المحاولة.', 'Could not remove assignment. Check your permissions and ticket state, then try again.') })
    } finally {
      setAssignmentBusy(null)
    }
  }

  const BackIcon = language === 'ar' ? ArrowRight : ArrowLeft

  return <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-[1400px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
    <PageHeader
      section={text('طلبات الصيانة', 'Maintenance requests')}
      current={text('تفاصيل البلاغ', 'Ticket details')}
      title={ticket ? text(`تفاصيل البلاغ ${ticket.number}`, `Ticket details ${ticket.number}`) : text('تفاصيل البلاغ', 'Ticket details')}
      description={text('عرض معلومات البلاغ والجهاز وسجل التحديثات والمرفقات المتاحة.', 'View ticket details, device info, timeline updates, and available attachments.')}
      actions={<Link to="/tickets" className="inline-flex h-10 items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-bold text-[#173b50] shadow-sm transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-700"><BackIcon size={16} aria-hidden="true" />{text('العودة إلى البلاغات', 'Back to tickets')}</Link>}
    />

    {loading && <LoadingState label={text('جارٍ تحميل تفاصيل البلاغ...', 'Loading ticket details...')} className="rounded-2xl border border-slate-200 bg-white" />}

    {!loading && error === 'unavailable' && <section role="status" className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-10 text-center">
      <ClipboardList size={24} className="mx-auto mb-3 text-amber-700" aria-hidden="true" /><h2 className="font-extrabold text-amber-950">{text('البلاغ غير متاح', 'Ticket unavailable')}</h2>
      <p className="mt-1 text-sm text-amber-900">{text('تعذر العثور على البلاغ أو لا تملك صلاحية عرضه.', 'The ticket could not be found or you do not have permission to view it.')}</p>
      <Link to="/tickets" className="mt-4 inline-flex h-10 items-center rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560]">{text('العودة إلى البلاغات', 'Back to tickets')}</Link>
    </section>}

    {!loading && error === 'error' && <section role="alert" className="flex min-h-44 flex-col items-center justify-center rounded-2xl border border-rose-200 bg-rose-50 px-5 text-center">
      <p className="text-sm font-semibold text-rose-800">{text('حدث خطأ أثناء تحميل تفاصيل البلاغ. يرجى المحاولة مرة أخرى.', 'An error occurred while loading ticket details. Please try again.')}</p>
      <button type="button" onClick={retry} className="mt-4 inline-flex h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-semibold text-white hover:bg-[#0e7560]"><RotateCw size={16} aria-hidden="true" />{text('إعادة المحاولة', 'Retry')}</button>
    </section>}

    {!loading && !error && ticket && <>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-slate-500">{text('رقم البلاغ', 'Ticket number')}</span>
          <span dir="ltr" className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-extrabold tracking-wide text-[#173b50]">{ticket.number}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-3 py-1.5 text-xs font-extrabold ${statusColors[ticket.status]}`}>{displayTicketStatus(ticket.status, language)}</span>
          <span className={`rounded-full px-3 py-1.5 text-xs font-extrabold ring-1 ring-inset ${priorityColors[ticket.priority]}`}>{text('الأولوية:', 'Priority:')} {displayTicketPriority(ticket.priority, language)}</span>
        </div>
      </div>

      {(statusActions.length > 0 || canEditPriority) && <section aria-label={text('إجراءات البلاغ', 'Ticket actions')} className="grid min-w-0 gap-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm lg:grid-cols-[minmax(0,1fr)_19rem] lg:items-start">
        {statusActions.length > 0 && <div className="grid min-w-0 content-start gap-3">
          <h2 className="whitespace-nowrap text-sm font-extrabold text-slate-700">{text('إجراءات تغيير الحالة', 'Status actions')}</h2>
          <div className="flex min-w-0 flex-wrap gap-2">
            {statusActions.map((status) => <button key={status} type="button" data-status={status} onClick={() => void changeStatus(status)} disabled={workflowBusy || assignmentBusy !== null || (status === 'resolved' && (linkedRecordsLoading || linkedRecordsError || !hasLinkedMaintenance))} className="min-h-10 min-w-[160px] flex-1 whitespace-nowrap rounded-lg border border-slate-200 bg-slate-50 px-3 text-sm font-bold text-[#173b50] transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-70">
              {workflowBusy ? text('جارٍ التحديث...', 'Updating...') : displayTicketStatus(status, language)}
            </button>)}
          </div>
          {statusActions.includes('resolved') && !hasLinkedMaintenance && <p role={linkedRecordsError ? 'alert' : 'status'} className={`rounded-lg px-3 py-2 text-xs ${linkedRecordsError ? 'bg-rose-50 text-rose-800' : 'bg-amber-50 text-amber-800'}`}>{linkedRecordsLoading ? text('جارٍ التحقق من سجل الصيانة...', 'Checking maintenance record...') : linkedRecordsError ? text('تعذر التحقق من سجل الصيانة. أعد تحميل الصفحة للمحاولة مجددًا.', 'Could not verify maintenance record. Reload the page to try again.') : text('يتطلب حل البلاغ وجود سجل صيانة مرتبط به.', 'Resolving a ticket requires a linked maintenance record.')}</p>}
        </div>}
        {canEditPriority && <div className="flex min-w-0 items-end gap-2 lg:w-[19rem]">
          <label className="min-w-0 flex-1 text-xs font-bold text-slate-600">{text('الأولوية', 'Priority')}
            <select value={selectedPriority} onChange={(event) => setSelectedPriorityState({ key: selectedPriorityKey, value: event.target.value as TicketPriority })} disabled={workflowBusy || assignmentBusy !== null} className="mt-1.5 min-h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800">
              <option value="low">{displayTicketPriority('low', language)}</option>
              <option value="medium">{displayTicketPriority('medium', language)}</option>
              <option value="high">{displayTicketPriority('high', language)}</option>
              <option value="critical">{displayTicketPriority('critical', language)}</option>
            </select>
          </label>
          <button type="button" onClick={() => void updatePriority()} disabled={workflowBusy || selectedPriority === ticket.priority || assignmentBusy !== null} className="min-h-10 rounded-lg bg-[#117d64] px-3 text-sm font-bold text-white hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70">{text('حفظ', 'Save')}</button>
        </div>}
        {workflowFeedback && <p role={workflowFeedback.type === 'error' ? 'alert' : 'status'} className={`rounded-lg px-3 py-2 text-sm lg:col-span-2 ${workflowFeedback.type === 'error' ? 'bg-rose-50 text-rose-800' : 'bg-emerald-50 text-emerald-800'}`}>{workflowFeedback.message}</p>}
      </section>}

      {user && canReadMaintenance(user.role) && ticket.device.id && <CoverageCard deviceId={ticket.device.id} title={text('تغطية عقد الصيانة', 'Maintenance contract coverage')} />}

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title={text('معلومات البلاغ', 'Ticket information')} icon={<ClipboardList size={18} className="text-[#0e7560]" aria-hidden="true" />}>
          <dl className="grid gap-x-5 gap-y-4 sm:grid-cols-2">
            <Field label={text('رقم البلاغ', 'Ticket number')} dir="ltr">{ticket.number}</Field>
            <Field label={text('التصنيف', 'Category')}>{displayTicketCategory(ticket.category, language)}</Field>
            <Field label={text('الحالة', 'Status')}><span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-bold ${statusColors[ticket.status]}`}>{displayTicketStatus(ticket.status, language)}</span></Field>
            <Field label={text('الأولوية', 'Priority')}><span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-bold ring-1 ring-inset ${priorityColors[ticket.priority]}`}>{displayTicketPriority(ticket.priority, language)}</span></Field>
            <Field label={text('تاريخ الإنشاء', 'Created at')}><span className="inline-flex items-center gap-1.5"><CalendarDays size={14} />{formatDate(ticket.created_at, language, true)}</span></Field>
            <Field label={text('آخر تحديث', 'Last updated')}><span className="inline-flex items-center gap-1.5"><Clock3 size={14} />{formatDate(ticket.updated_at, language, true)}</span></Field>
            {ticket.resolved_at && <Field label={text('تاريخ الحل', 'Resolved at')}>{formatDate(ticket.resolved_at, language, true)}</Field>}
            <div className="sm:col-span-2"><Field label={text('وصف المشكلة', 'Issue description')}>{displayDemoTicketText(ticket.description, language)}</Field></div>
          </dl>
        </Panel>

        <Panel title={text('معلومات الجهاز', 'Device information')} icon={<Wrench size={18} className="text-[#0e7560]" aria-hidden="true" />}>
          <dl className="grid gap-x-5 gap-y-3 sm:grid-cols-2">
            <Field label={text('اسم الجهاز', 'Device name')}>{displayDeviceName(ticket.device.name, language)}</Field>
            <Field label={text('رمز الجهاز', 'Device code')} dir="ltr">{ticket.device.device_code}</Field>
            <Field label={text('القسم', 'Department')}>{ticket.device.department_name ? displayDepartmentName(ticket.device.department_name, language) : text('غير متوفر', 'Not available')}</Field>
            <Field label={text('المستشفى', 'Hospital')}>{hospitalName ? displayHospitalName(hospitalName, language) : text('اسم المستشفى غير متوفر', 'Hospital name not available')}</Field>
          </dl>
        </Panel>

        <Panel title={text('الأشخاص والإسناد', 'People & assignment')} icon={<UserRoundCheck size={18} className="text-[#0e7560]" aria-hidden="true" />}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-sky-100 bg-sky-50/50 p-3">
              <p className="mb-2 text-xs font-extrabold text-sky-900">{text('مقدّم البلاغ', 'Reported by')}</p>
              <Person name={ticket.reported_by.name} role={ticket.reported_by.role} language={language} />
            </div>
            <div className="rounded-xl border border-emerald-100 bg-emerald-50/40 p-3">
              <div className="mb-2 flex items-center gap-2 text-xs font-extrabold text-emerald-900"><UserRoundCheck size={14} aria-hidden="true" />{text('الفنيون المسند إليهم', 'Assigned technicians')}</div>
              {ticket.assignees.length ? <div className="space-y-2">
                {ticket.assignees.map((assignee, index) => <div key={`${assignee.id ?? assignee.role}-${assignee.assigned_at}-${index}`} className="flex items-start gap-2">
                  <div className="min-w-0 flex-1"><Person name={assignee.name} role={assignee.role} language={language} /></div>
                  {(canManageAssignments || (canSelfUnassign && assignee.id === user?.id)) && <button type="button" title={text('إزالة الإسناد', 'Unassign')} aria-label={text(`إزالة إسناد ${displayDemoPersonName(assignee.name, language)}`, `Unassign ${displayDemoPersonName(assignee.name, language)}`)} disabled={Boolean(assignmentBusy) || cannotRemoveFinalAssignee} onClick={() => void removeAssignment(assignee)} className="mt-2 inline-flex h-9 shrink-0 items-center gap-1 rounded-lg border border-rose-200 bg-white px-2 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-70"><UserMinus size={14} aria-hidden="true" />{text('إزالة', 'Remove')}</button>}
                </div>)}
              </div> : <p className="rounded-xl border border-dashed border-slate-200 bg-white px-3 py-4 text-center text-sm text-slate-500">{text('لم يُسند البلاغ إلى أي فني حتى الآن.', 'No technician has been assigned to this ticket yet.')}</p>}

              {staffLoading && <p role="status" className="mt-3 text-xs text-slate-500">{text('جارٍ تحميل الفنيين المتاحين...', 'Loading available technicians...')}</p>}
              {!staffLoading && staffError && <div role="alert" className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"><p>{text('تعذر تحميل قائمة الفنيين.', 'Could not load technician list.')}</p><button type="button" onClick={() => setStaffRetryKey((key) => key + 1)} className="mt-2 font-bold underline">{text('إعادة المحاولة', 'Retry')}</button></div>}

              {canManageAssignments && !staffLoading && !staffError && <div className="mt-3 border-t border-emerald-100 pt-3">
                {unassignedStaff.length ? <div className="flex flex-col gap-2 sm:flex-row">
                  <label className="min-w-0 flex-1 text-xs font-bold text-slate-600">{text('إسناد إلى فني', 'Assign to technician')}
                    <select value={selectedStaffId} onChange={(event) => setSelectedStaffId(event.target.value)} disabled={Boolean(assignmentBusy)} className="mt-1.5 min-h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800">
                      <option value="">{text('اختر فنيًا', 'Select technician')}</option>
                      {unassignedStaff.map((person) => <option key={person.id} value={person.id ?? ''}>{displayDemoPersonName(person.name, language)} — {displayRoleLabel(person.role, language)}</option>)}
                    </select>
                  </label>
                  <button type="button" onClick={() => void assignStaff(selectedStaffId)} disabled={!selectedStaffId || Boolean(assignmentBusy)} className="mt-auto inline-flex min-h-10 items-center justify-center gap-1.5 rounded-lg bg-[#117d64] px-3 text-sm font-bold text-white hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70"><UserPlus size={16} aria-hidden="true" />{assignmentBusy ? text('جارٍ الإسناد...', 'Assigning...') : text('إسناد الفني', 'Assign')}</button>
                </div> : <p className="text-xs text-slate-500">{text('لا يوجد فنيون آخرون متاحون للإسناد في هذا المستشفى.', 'No other technicians are available for assignment in this hospital.')}</p>}
              </div>}

              {canSelfAssign && !staffLoading && !staffError && <button type="button" onClick={() => user && void assignStaff(user.id)} disabled={Boolean(assignmentBusy)} className="mt-3 inline-flex min-h-10 w-full items-center justify-center gap-2 rounded-lg bg-[#117d64] px-3 text-sm font-bold text-white hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70"><UserPlus size={16} aria-hidden="true" />{text('إسناد البلاغ إليّ', 'Assign to me')}</button>}
              {user?.role === 'technician' && ticket.assignees.some((person) => person.id === user.id) && <p className="mt-3 rounded-lg bg-emerald-50 px-3 py-2 text-center text-xs font-semibold text-emerald-800">{text('أنت مسند إلى هذا البلاغ.', 'You are assigned to this ticket.')}</p>}
              {user?.role === 'technician' && !['open', 'assigned'].includes(ticket.status) && <p className="mt-3 text-xs text-slate-500">{text('يمكن للفني إسناد البلاغ إلى نفسه عندما تكون حالته مفتوحًا أو مسندًا.', 'Technicians can self-assign when the ticket status is open or assigned.')}</p>}
              {user?.role === 'technician' && cannotRemoveFinalAssignee && canSelfUnassign && <p className="mt-3 text-xs text-slate-500">{text('يجب إبقاء فني واحد على الأقل مسندًا إلى البلاغ أثناء التنفيذ أو انتظار قطع الغيار.', 'At least one technician must remain assigned while in progress or waiting for parts.')}</p>}
              {['admin', 'biomedical_engineer'].includes(user?.role ?? '') && ['resolved', 'closed', 'cancelled'].includes(ticket.status) && <p className="mt-3 text-xs text-slate-500">{text('لا يمكن تعديل إسناد بلاغ محلول أو مغلق أو ملغى.', 'Cannot modify assignments for a resolved, closed, or cancelled ticket.')}</p>}
            </div>
          </div>
          {assignmentFeedback && <p role={assignmentFeedback.type === 'error' ? 'alert' : 'status'} className={`mt-3 rounded-lg px-3 py-2 text-sm ${assignmentFeedback.type === 'error' ? 'bg-rose-50 text-rose-800' : 'bg-emerald-50 text-emerald-800'}`}>{assignmentFeedback.message}</p>}
        </Panel>

        <div className="xl:col-span-2">
          <Panel title={text('سجل الصيانة المرتبط', 'Linked maintenance records')} icon={<Wrench size={18} className="text-[#0e7560]" aria-hidden="true" />}>
            <div className="flex flex-col gap-3 border-b border-slate-100 pb-4 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-sm leading-6 text-slate-600">{text('تظهر هنا سجلات العمل المرتبطة بهذا البلاغ وجهازه.', 'Work records linked to this ticket and its device appear here.')}</p>
              {canCreateLinkedRecord
                ? <button type="button" onClick={() => { setMaintenanceFeedback(null); setMaintenanceModalOpen(true) }} className="inline-flex min-h-10 shrink-0 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white transition hover:bg-[#0e7560] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-700"><Plus size={16} aria-hidden="true" />{text('إنشاء سجل صيانة', 'Create maintenance record')}</button>
                : createRecordUnavailableReason && <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">{createRecordUnavailableReason}</p>}
            </div>

            {maintenanceFeedback && <p role={maintenanceFeedback.type === 'error' ? 'alert' : 'status'} className={`mt-3 rounded-lg px-3 py-2 text-sm ${maintenanceFeedback.type === 'error' ? 'bg-rose-50 text-rose-800' : 'bg-emerald-50 text-emerald-800'}`}>{maintenanceFeedback.message}</p>}
            {linkedRecordsLoading && <p role="status" className="py-4 text-center text-sm text-slate-500">{text('جارٍ تحميل سجلات الصيانة المرتبطة...', 'Loading linked maintenance records...')}</p>}
            {!linkedRecordsLoading && linkedRecordsError && <div role="alert" className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800"><span>{text('تعذر تحميل سجلات الصيانة.', 'Could not load maintenance records.')}</span><button type="button" onClick={() => setLinkedRecordsRetryKey((key) => key + 1)} className="font-bold underline">{text('إعادة المحاولة', 'Retry')}</button></div>}
            {!linkedRecordsLoading && !linkedRecordsError && linkedRecords.some((record) => record.ticket_id === ticket.id && record.device.id === ticket.device.id) && <ul className="mt-3 space-y-3">{linkedRecords.filter((record) => record.ticket_id === ticket.id && record.device.id === ticket.device.id).map((record) => <li key={record.id} className="rounded-xl border border-slate-100 bg-slate-50/70 p-4">
              <dl className="grid gap-3 sm:grid-cols-3">
                <Field label={text('نوع الصيانة', 'Maintenance type')}>{displayMaintenanceType(record.maintenance_type.name, language)}</Field>
                <Field label={text('تاريخ التنفيذ', 'Performed at')}>{formatDate(record.performed_at, language, true)}</Field>
                {record.performed_by?.name && <Field label={text('منفذ العمل', 'Performed by')}>{displayDemoPersonName(record.performed_by.name, language)}</Field>}
                <div className="sm:col-span-3"><Field label={text('وصف العمل المنفذ', 'Work description')}>{displayDemoMaintenanceText(record.description, language)}</Field></div>
              </dl>
            </li>)}</ul>}
            {!linkedRecordsLoading && !linkedRecordsError && linkedRecords.length === 0 && canReadMaintenance(user?.role ?? 'department_user') && <p className="mt-3 rounded-xl border border-dashed border-slate-200 px-3 py-5 text-center text-sm text-slate-500">{text('لا توجد سجلات صيانة مرتبطة بهذا البلاغ حتى الآن.', 'No maintenance records are linked to this ticket yet.')}</p>}
          </Panel>
        </div>

        <Panel title={text('المرفقات', 'Attachments')} icon={<Paperclip size={18} className="text-[#0e7560]" aria-hidden="true" />}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-500">{text(`صور JPEG أو PNG · ${ticket.attachments.length} / ٣`, `JPEG or PNG images · ${ticket.attachments.length} / 3`)}</p>
            {canUploadTicketAttachment && <label className="inline-flex min-h-10 cursor-pointer items-center justify-center gap-2 rounded-lg bg-[#117d64] px-3 text-xs font-bold text-white transition hover:bg-[#0e7560] has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60">
              <ImagePlus size={16} aria-hidden="true" />{attachmentBusy ? text('جارٍ رفع الصور...', 'Uploading images...') : text('إضافة صور', 'Add images')}
              <input type="file" accept="image/jpeg,image/png" multiple onChange={(event) => void uploadTicketAttachments(event)} disabled={attachmentBusy || ticket.attachments.length >= 3} className="sr-only" />
            </label>}
          </div>
          {attachmentFeedback && <p role={attachmentFeedback.type === 'error' ? 'alert' : 'status'} className={`mb-3 rounded-lg px-3 py-2 text-sm ${attachmentFeedback.type === 'error' ? 'bg-rose-50 text-rose-800' : 'bg-emerald-50 text-emerald-800'}`}>{attachmentFeedback.message}</p>}
          {ticket.attachments.length ? <ul className="divide-y divide-slate-100">{ticket.attachments.map((attachment) => <li key={attachment.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
            <div className="min-w-0"><p className="break-all text-sm font-bold text-slate-800">{attachment.file_name ?? text('ملف مرفق', 'Attached file')}</p><p className="mt-1 text-xs text-slate-500">{text('تاريخ الإضافة:', 'Added:')} {formatDate(attachment.created_at, language, true)}{formatLocalizedFileSize(attachment.file_size_bytes, language) ? ` · ${text('الحجم:', 'Size:')} ${formatLocalizedFileSize(attachment.file_size_bytes, language)}` : ''}</p></div>
            <button type="button" onClick={() => void openTicketAttachment(attachment.id)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-[#173b50] hover:bg-slate-50" aria-label={text(`فتح المرفق ${attachment.file_name ?? ''}`, `Open attachment ${attachment.file_name ?? ''}`)}><Download size={14} aria-hidden="true" />{text('فتح المرفق', 'Open attachment')}</button>
          </li>)}</ul> : <p className="rounded-xl border border-dashed border-slate-200 px-3 py-6 text-center text-sm text-slate-500">{text('لا توجد مرفقات لهذا البلاغ.', 'No attachments for this ticket.')}</p>}
        </Panel>

        <Panel title={text('سجل البلاغ', 'Ticket timeline')} icon={<Clock3 size={18} className="text-[#0e7560]" aria-hidden="true" />}>
          {timelineItems.length ? <ol className="space-y-0">{timelineItems.map((event, index) => <li key={`${event.at}-${event.kind}-${index}`} className="relative flex gap-3 pb-5 last:pb-0">
            {index < timelineItems.length - 1 && <span className="absolute start-[7px] top-4 h-full w-px bg-slate-200" aria-hidden="true" />}
            <span className={`relative mt-1 h-4 w-4 shrink-0 rounded-full border-[3px] border-white ring-1 ${event.kind === 'created' ? 'bg-sky-500 ring-sky-200' : event.kind === 'assigned' ? 'bg-emerald-500 ring-emerald-200' : event.kind === 'deleted' ? 'bg-rose-500 ring-rose-200' : 'bg-[#117d64] ring-emerald-200'}`} aria-hidden="true" />
            <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1"><h3 className="text-sm font-extrabold text-slate-800">{getTimelineEventLabel(event.kind, language)}</h3><time dateTime={event.at} className="text-xs text-slate-500">{formatDate(event.at, language, true)}</time></div>
              <p className="mt-1 text-sm leading-6 text-slate-700">{event.kind === 'work_performed' ? displayDemoMaintenanceText(event.message, language) : displayTicketTimelineMessage(event.message, language, event.kind)}</p><div className="mt-1 flex flex-wrap gap-x-3 text-xs text-slate-500"><span>{text('الحالة:', 'Status:')} {displayTicketStatus(event.status, language)}</span>{event.actor && <span>{text('بواسطة:', 'By:')} {displayDemoPersonName(event.actor, language)}</span>}</div>
            </div>
          </li>)}</ol> : <p className="rounded-xl border border-dashed border-slate-200 px-3 py-6 text-center text-sm text-slate-500">{text('لا توجد أحداث مسجلة لهذا البلاغ حتى الآن.', 'No events recorded for this ticket yet.')}</p>}
        </Panel>
      </div>
      {maintenanceModalOpen && ticket && maintenanceCaller && canCreateLinkedRecord && <TicketMaintenanceRecordModal ticket={ticket} caller={maintenanceCaller} onClose={() => setMaintenanceModalOpen(false)} onCreated={onMaintenanceRecordCreated} />}
    </>}
  </main>
}
