import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus } from 'lucide-react'

import { ApiError } from '../../../../services/apiClient'
import { apiErrorText } from '../../../../locales/apiErrors'
import type { Language } from '../../../../locales/translations'
import { IncludeArchivedSwitch } from '../../../../components/ui/ArchivedDevices'
import { onLiveDevices } from '../../../../utils/liveDevices'
import PageHeader from '../../../../components/layout/PageHeader'
import ReportButton from '../../../../components/ui/ReportButton'
import { useAuth } from '../../../auth/context/AuthContext'
import { deviceService } from '../../../../services/device.service'
import { maintenanceService } from '../../../../services/maintenance.service'
import { subscribeDomainEvents } from '../../../../services/domainEvents'
import type { DeviceResponse } from '../../../../types/device.types'
import type {
  MaintenanceCallerContext,
  MaintenanceDeviceSummary,
  MaintenanceRecordCreate,
  MaintenanceRecordResponse,
  MaintenanceRecordUpdate,
  PartUse,
  PartUseUpdate,
  MaintenanceScheduleResponse,
  MaintenanceTypeResponse,
  MaintenancePartStock,
} from '../../../../types/maintenance.types'
import { useInventoryItems } from '../../../inventory/hooks/useInventoryData'
import {
  canAddMaintenancePart,
  canCorrectMaintenancePart,
  canCorrectMaintenanceRecord,
  canCreateMaintenanceRecord,
  canReadMaintenance,
} from '../../../../utils/maintenancePermissions'
import { getLocalDateString } from '../../dashboard/utils/maintenanceDate'
import MaintenanceRecordDetails from '../components/MaintenanceRecordDetails'
import MaintenanceRecordFilters, { type MaintenanceRecordFilterValue } from '../components/MaintenanceRecordFilters'
import MaintenanceRecordForm from '../components/MaintenanceRecordForm'
import MaintenanceRecordTable from '../components/MaintenanceRecordTable'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../../locales/direction.utils'
import { displayDemoMaintenanceText, displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

const PAGE_SIZE = 10

function errorMessage(reason: unknown, text: (ar: string, en: string) => string, language: Language) {
  if (reason instanceof ApiError && /contract|visit|company|external/i.test(reason.message)) return apiErrorText(reason, language)
  if (!(reason instanceof Error)) return text('حدث خطأ أثناء تنفيذ العملية.', 'An error occurred while performing the operation.')
  if (reason.message.includes('future')) return text('لا يمكن أن يكون تاريخ التنفيذ في المستقبل.', 'The execution date cannot be in the future.')
  if (reason.message.includes('description')) return text('أدخل وصفًا للعمل المنفذ لا يتجاوز 4000 حرف.', 'Enter a work description not exceeding 4,000 characters.')
  if (reason.message.includes('problem')) return text('يجب ألا يتجاوز وصف المشكلة 4000 حرف.', 'The problem description must not exceed 4,000 characters.')
  if (reason.message.includes('maintenance_result')) return text('يجب ألا تتجاوز نتيجة الصيانة 4000 حرف.', 'The maintenance result must not exceed 4,000 characters.')
  if (reason.message.includes('notes')) return text('يجب ألا تتجاوز الملاحظات 4000 حرف.', 'Notes must not exceed 4,000 characters.')
  if (reason.message.includes('Attachment file_name')) return text('أدخل اسم ملف لا يتجاوز 255 حرفًا.', 'Enter a file name not exceeding 255 characters.')
  if (reason.message.includes('Attachment file_type')) return text('أدخل نوع ملف لا يتجاوز 150 حرفًا.', 'Enter a file type not exceeding 150 characters.')
  if (reason.message.includes('attachment metadata entries')) return text('الحد الأقصى 10 بيانات مرفقات لكل سجل.', 'Maximum 10 attachment metadata entries per record.')
  if (reason.message.includes('scheduled maintenance record')) return text('لا يمكن تغيير تاريخ سجل مرتبط بجدول صيانة.', 'Cannot change the date of a record linked to a maintenance schedule.')
  if (reason.message.includes('not found')) return text('لم يتم العثور على السجل أو لا تملك صلاحية الوصول إليه.', 'The record was not found or you do not have permission to access it.')
  if (reason.message.includes('Only') || reason.message.includes('available')) return text('لا تملك الصلاحية اللازمة لتنفيذ هذه العملية.', 'You do not have permission to perform this operation.')
  return text('تعذر إتمام العملية. تحقق من البيانات وحاول مرة أخرى.', 'Could not complete the operation. Check your data and try again.')
}

function toDeviceSummary(device: DeviceResponse): MaintenanceDeviceSummary {
  return {
    id: device.id,
    device_code: device.device_code,
    name: device.name,
    department_id: device.department_id,
    department_name: device.department_name,
    is_archived: device.is_archived,
  }
}

function MaintenanceRecordsPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const locale = getLanguageLocale(language)
  const { data: inventoryItems, loading: inventoryLoading, error: inventoryError, retry: retryInventory } = useInventoryItems()
  const canRead = user ? canReadMaintenance(user.role) : false
  const canCreate = user ? canCreateMaintenanceRecord(user.role) : false
  const canCorrect = user ? canCorrectMaintenanceRecord(user.role) : false
  const caller = useMemo<MaintenanceCallerContext | null>(() => user ? ({
    user_id: user.id,
    full_name: user.full_name,
    organization_id: user.organization_id,
    hospital_id: user.hospital_id,
    role: user.role,
  }) : null, [user])
  const partStock = useMemo<MaintenancePartStock[]>(() => inventoryItems.map((item) => ({
    hospital_id: item.hospital_id,
    part: item.part,
    quantity_on_hand: item.quantity_on_hand,
    reorder_threshold: item.reorder_threshold,
  })), [inventoryItems])

  const [allRecords, setRecords] = useState<MaintenanceRecordResponse[]>([])
  const [includeArchived, setIncludeArchived] = useState(false)
  const records = useMemo(() => includeArchived ? allRecords : onLiveDevices(allRecords), [allRecords, includeArchived])
  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [schedules, setSchedules] = useState<MaintenanceScheduleResponse[]>([])
  const [types, setTypes] = useState<MaintenanceTypeResponse[]>([])
  const [filters, setFilters] = useState<MaintenanceRecordFilterValue>({
    search: '', deviceId: '', typeId: '', performerId: '', performedFrom: '', performedTo: '',
  })
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [formOpen, setFormOpen] = useState(false)
  const [formRecord, setFormRecord] = useState<MaintenanceRecordResponse | null>(null)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [detailOpen, setDetailOpen] = useState(false)
  const [detailRecord, setDetailRecord] = useState<MaintenanceRecordResponse | null>(null)
  const [detailRequestedRecord, setDetailRequestedRecord] = useState<MaintenanceRecordResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)

  useEffect(() => {
    return subscribeDomainEvents(['maintenance', 'devices', 'inventory'], () => {
      setReloadKey((key) => key + 1)
    })
  }, [])

  useEffect(() => {
    let active = true
    if (!caller || !canRead) {
      return () => { active = false }
    }

    async function loadPageData() {
      setLoading(true)
      setError(null)
      try {
        const pageSize = 100
        const [firstRecords, firstDevices, maintenanceTypes, firstSchedules] = await Promise.all([
          maintenanceService.listRecords({ page: 1, page_size: pageSize, sort: 'performed_at', order: 'desc' }, caller!),
          deviceService.listDevices({
            page: 1,
            page_size: pageSize,
            include_archived: false,
            hospital_id: caller!.hospital_id,
          }),
          maintenanceService.listTypes(caller!),
          maintenanceService.listSchedules({ page: 1, page_size: pageSize, include_inactive: false, sort: 'next_due_date', order: 'asc' }, caller!),
        ])
        const recordPageCount = Math.ceil(firstRecords.total / pageSize)
        const devicePageCount = Math.ceil(firstDevices.total / pageSize)
        const schedulePageCount = Math.ceil(firstSchedules.total / pageSize)
        const [recordPages, devicePages, remainingSchedulePages] = await Promise.all([
          Promise.all(Array.from({ length: Math.max(0, recordPageCount - 1) }, (_, index) =>
            maintenanceService.listRecords({ page: index + 2, page_size: pageSize, sort: 'performed_at', order: 'desc' }, caller!),
          )),
          Promise.all(Array.from({ length: Math.max(0, devicePageCount - 1) }, (_, index) =>
            deviceService.listDevices({
              page: index + 2,
              page_size: pageSize,
              include_archived: false,
              hospital_id: caller!.hospital_id,
            }),
          )),
          Promise.all(Array.from({ length: Math.max(0, schedulePageCount - 1) }, (_, index) =>
            maintenanceService.listSchedules({ page: index + 2, page_size: pageSize, include_inactive: false, sort: 'next_due_date', order: 'asc' }, caller!),
          )),
        ])
        if (!active) return
        setRecords([...firstRecords.items, ...recordPages.flatMap((result) => result.items)])
        setDevices([...firstDevices.items, ...devicePages.flatMap((result) => result.items)])
        setSchedules([...firstSchedules.items, ...remainingSchedulePages.flatMap((result) => result.items)])
        setTypes(maintenanceTypes)
      } catch (reason) {
        if (active) setError(errorMessage(reason, text, language))
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadPageData()
    return () => { active = false }
  }, [caller, canRead, reloadKey, text, language])

  const filterDevices = useMemo(() => {
    const all = new Map<string, MaintenanceDeviceSummary>()
    records.forEach((record) => all.set(record.device.id, record.device))
    devices.forEach((device) => all.set(device.id, toDeviceSummary(device)))
    return [...all.values()].sort((left, right) =>
      displayDeviceName(left.name, language).localeCompare(displayDeviceName(right.name, language), locale),
    )
  }, [devices, records, language, locale])

  const filteredRecords = useMemo(() => {
    const query = filters.search.trim().toLocaleLowerCase(locale)
    return records.filter((record) => {
      if (filters.deviceId && record.device.id !== filters.deviceId) return false
      if (filters.typeId && record.maintenance_type.id !== filters.typeId) return false
      if (filters.performerId && record.performed_by.id !== filters.performerId) return false
      const performedDate = getLocalDateString(new Date(record.performed_at))
      if (filters.performedFrom && performedDate < filters.performedFrom) return false
      if (filters.performedTo && performedDate > filters.performedTo) return false
      if (query) {
        const searchable = [
          record.device.name,
          displayDeviceName(record.device.name, language),
          record.device.device_code,
          record.maintenance_type.name,
          displayMaintenanceType(record.maintenance_type.name, language),
          record.performed_by.name,
          record.description,
          displayDemoMaintenanceText(record.description, language),
          record.ticket_number ?? '',
        ].join(' ').toLocaleLowerCase(locale)
        if (!searchable.includes(query)) return false
      }
      return true
    })
  }, [filters, records, language, locale])

  const totalPages = Math.max(1, Math.ceil(filteredRecords.length / PAGE_SIZE))
  const pageRecords = filteredRecords.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  function updateFilters(next: MaintenanceRecordFilterValue) {
    setFilters(next)
    setPage(1)
  }

  function resetFilters() {
    setFilters({ search: '', deviceId: '', typeId: '', performerId: '', performedFrom: '', performedTo: '' })
    setPage(1)
  }

  const retryLoad = useCallback(() => setReloadKey((key) => key + 1), [])

  function openCreateForm() {
    setSuccessMessage(null)
    setFormRecord(null)
    setFormError(null)
    setFormOpen(true)
  }

  function openEditForm(record: MaintenanceRecordResponse) {
    setSuccessMessage(null)
    setDetailOpen(false)
    setFormRecord(record)
    setFormError(null)
    setFormOpen(true)
  }

  async function openDetails(record: MaintenanceRecordResponse) {
    if (!caller) return
    setDetailRequestedRecord(record)
    setDetailOpen(true)
    setDetailRecord(null)
    setDetailLoading(true)
    setDetailError(null)
    try {
      const detail = await maintenanceService.getRecord(record.id, caller)
      setDetailRecord(detail)
    } catch (reason) {
      setDetailError(errorMessage(reason, text, language))
    } finally {
      setDetailLoading(false)
    }
  }

  function retryDetails() {
    if (detailRequestedRecord) void openDetails(detailRequestedRecord)
  }

  async function updateRecordParts(action: 'add' | 'update' | 'remove', partId: string, quantity?: number) {
    if (!caller || !detailRecord) return
    let updated: MaintenanceRecordResponse
    if (action === 'add') {
      const input: PartUse = { part_id: partId, quantity: quantity ?? 0 }
      updated = await maintenanceService.addPart(detailRecord.id, input, caller)
    } else if (action === 'update') {
      const input: PartUseUpdate = { quantity: quantity ?? 0 }
      updated = await maintenanceService.updatePart(detailRecord.id, partId, input, caller)
    } else {
      updated = await maintenanceService.removePart(detailRecord.id, partId, caller)
    }
    setDetailRecord(updated)
    setRecords((current) => current.map((record) => record.id === updated.id ? updated : record))
    retryInventory()
  }

  async function submitRecord(value: MaintenanceRecordCreate | MaintenanceRecordUpdate) {
    if (!caller || saving) return
    setSaving(true)
    setFormError(null)
    try {
      const saved = formRecord
        ? await maintenanceService.updateRecord(formRecord.id, value as MaintenanceRecordUpdate, caller)
        : await maintenanceService.createRecord(value as MaintenanceRecordCreate, caller)
      setRecords((current) => {
        const next = formRecord
          ? current.map((record) => record.id === saved.id ? saved : record)
          : [saved, ...current]
        return next.sort((left, right) => right.performed_at.localeCompare(left.performed_at))
      })
      setDetailRecord(saved)
      setDetailOpen(true)
      setFormOpen(false)
      setFormRecord(null)
      setPage(1)
      setSuccessMessage(
        formRecord
          ? text('تم تحديث سجل الصيانة بنجاح.', 'Maintenance record updated successfully.')
          : text('تم تسجيل الصيانة بنجاح.', 'Maintenance record logged successfully.'),
      )
    } catch (reason) {
      setFormError(errorMessage(reason, text, language))
    } finally {
      setSaving(false)
    }
  }

  if (!canRead) {
    return (
      <main dir={direction} className="mx-auto max-w-[1600px] rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">
        {text('لا تملك صلاحية الاطلاع على سجلات الصيانة.', 'You do not have permission to view maintenance records.')}
      </main>
    )
  }

  return (
    <main dir={direction} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-10 text-slate-800">
      <PageHeader
        section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')}
        current={text('سجلات الصيانة', 'Maintenance records')}
        title={text('سجلات الصيانة', 'Maintenance records')}
        description={text('استعرض الأعمال المنفذة على الأجهزة الطبية، وابحث في تفاصيلها وسجّل صيانة جديدة.', 'Review work performed on medical devices, search details, and log new maintenance.')}
        actions={<div className="flex flex-wrap gap-2"><ReportButton type="maintenance_records" title={text('تقرير أعمال الصيانة', 'Maintenance records report')} excel filters={{ search: filters.search.trim(), device_id: filters.deviceId, maintenance_type_id: filters.typeId, performed_by: filters.performerId, date_from: filters.performedFrom, date_to: filters.performedTo }} />{canCreate && <button type="button" onClick={openCreateForm} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-semibold text-white transition hover:bg-[#0e7560] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978] focus-visible:ring-offset-2"><Plus size={18} aria-hidden="true" />{text('تسجيل صيانة منفذة', 'Log maintenance')}</button>}</div>}
      />

      {successMessage && <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800">{successMessage}</p>}

      <IncludeArchivedSwitch
        checked={includeArchived}
        onChange={(checked) => { setIncludeArchived(checked); updateFilters({ ...filters, deviceId: '', performerId: '' }) }}
        note={includeArchived ? undefined : text('تقرير أعمال الصيانة يشمل الأجهزة المؤرشفة أيضًا.', 'The maintenance records report also covers archived devices.')}
      />
      <MaintenanceRecordFilters value={filters} devices={filterDevices} types={types} records={records} onChange={updateFilters} onReset={resetFilters} />
      <MaintenanceRecordTable
        records={pageRecords}
        totalRecords={filteredRecords.length}
        totalPages={totalPages}
        page={page}
        pageSize={PAGE_SIZE}
        hasRecords={records.length > 0}
        loading={loading}
        error={error}
        canCreate={canCreate}
        onRetry={retryLoad}
        onResetFilters={resetFilters}
        onCreate={openCreateForm}
        onPageChange={setPage}
        onOpen={openDetails}
      />

      {formOpen && <MaintenanceRecordForm key={formRecord?.id ?? 'new-maintenance-record'} record={formRecord} devices={devices.filter((device) => !device.is_archived)} schedules={schedules} types={types} saving={saving} error={formError} onCancel={() => { if (!saving) setFormOpen(false) }} onSubmit={submitRecord} />}
      {detailOpen && <MaintenanceRecordDetails
        record={detailRecord}
        loading={detailLoading}
        error={detailError}
        canCorrect={canCorrect}
        canAddParts={Boolean(user && detailRecord && canAddMaintenancePart(user.role, detailRecord.performed_by.id === user.id))}
        canCorrectParts={Boolean(user && canCorrectMaintenancePart(user.role))}
        partStock={detailRecord ? partStock.filter((stock) => stock.hospital_id === detailRecord.hospital_id) : []}
        partStockLoading={inventoryLoading}
        partStockError={inventoryError}
        onRetryPartStock={retryInventory}
        onAddPart={(partId, quantity) => updateRecordParts('add', partId, quantity)}
        onUpdatePart={(partId, quantity) => updateRecordParts('update', partId, quantity)}
        onRemovePart={(partId) => updateRecordParts('remove', partId)}
        onRetry={retryDetails}
        onClose={() => setDetailOpen(false)}
        onEdit={openEditForm}
      />}
    </main>
  )
}

export default MaintenanceRecordsPage
