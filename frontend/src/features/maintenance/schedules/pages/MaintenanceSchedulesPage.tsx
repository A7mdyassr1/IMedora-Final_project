import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus } from 'lucide-react'

import PageHeader from '../../../../components/layout/PageHeader'
import ReportButton from '../../../../components/ui/ReportButton'
import { useAuth } from '../../../auth/context/AuthContext'
import { maintenanceService } from '../../../../services/maintenance.service'
import { deviceService } from '../../../../services/device.service'
import { subscribeDomainEvents } from '../../../../services/domainEvents'
import type { DeviceResponse } from '../../../../types/device.types'
import type {
  MaintenanceCallerContext,
  MaintenanceScheduleCreate,
  MaintenanceScheduleResponse,
  MaintenanceScheduleUpdate,
  MaintenanceTypeResponse,
} from '../../../../types/maintenance.types'
import {
  canManageMaintenanceSchedules,
  canReadMaintenance,
} from '../../../../utils/maintenancePermissions'
import MaintenanceScheduleFilters, {
  type ScheduleFiltersValue,
} from '../components/MaintenanceScheduleFilters'
import MaintenanceScheduleForm from '../components/MaintenanceScheduleForm'
import MaintenanceScheduleTable from '../components/MaintenanceScheduleTable'
import { getLocalDateString } from '../../dashboard/utils/maintenanceDate'
import { getLanguageDirection, getLanguageLocale } from '../../../../locales/direction.utils'
import { useLanguage } from '../../../../locales/languageStore'
import { displayDeviceName } from '../../../../locales/displayLabels'

function errorMessage(reason: unknown, fallback: string) {
  return reason instanceof Error ? reason.message : fallback
}

function MaintenanceSchedulesPage() {
  const { language, text, t } = useLanguage()
  const { user } = useAuth()
  const canRead = user ? canReadMaintenance(user.role) : false
  const canManage = user ? canManageMaintenanceSchedules(user.role) : false
  const caller = useMemo<MaintenanceCallerContext | null>(
    () => user ? {
      user_id: user.id,
      full_name: user.full_name,
      organization_id: user.organization_id,
      hospital_id: user.hospital_id,
      role: user.role,
    } : null,
    [user],
  )

  const [schedules, setSchedules] = useState<MaintenanceScheduleResponse[]>([])
  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [maintenanceTypes, setMaintenanceTypes] = useState<MaintenanceTypeResponse[]>([])
  const [filters, setFilters] = useState<ScheduleFiltersValue>({
    search: '',
    deviceId: '',
    departmentId: '',
    maintenanceTypeId: '',
    status: 'all',
  })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [formOpen, setFormOpen] = useState(false)
  const [editingSchedule, setEditingSchedule] = useState<MaintenanceScheduleResponse | null>(null)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [pendingScheduleId, setPendingScheduleId] = useState<string | null>(null)

  useEffect(() => {
    return subscribeDomainEvents(['maintenance', 'devices'], () => {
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
        const [firstSchedules, types, firstDevices] = await Promise.all([
          maintenanceService.listSchedules({
            page: 1,
            page_size: 100,
            include_inactive: true,
            sort: 'next_due_date',
            order: 'asc',
          }, caller!),
          maintenanceService.listTypes(caller!),
          deviceService.listDevices({
            page: 1,
            page_size: 100,
            include_archived: false,
            hospital_id: caller!.hospital_id,
          }),
        ])

        const schedulePages = Math.ceil(firstSchedules.total / firstSchedules.page_size)
        const devicePages = Math.ceil(firstDevices.total / firstDevices.page_size)
        const [remainingSchedulePages, remainingDevicePages] = await Promise.all([
          Promise.all(Array.from({ length: Math.max(0, schedulePages - 1) }, (_, index) =>
            maintenanceService.listSchedules({
              page: index + 2,
              page_size: 100,
              include_inactive: true,
              sort: 'next_due_date',
              order: 'asc',
            }, caller!),
          )),
          Promise.all(Array.from({ length: Math.max(0, devicePages - 1) }, (_, index) =>
            deviceService.listDevices({
              page: index + 2,
              page_size: 100,
              include_archived: false,
              hospital_id: caller!.hospital_id,
            }),
          )),
        ])

        if (!active) return
        setSchedules([
          ...firstSchedules.items,
          ...remainingSchedulePages.flatMap((page) => page.items),
        ])
        setDevices([
          ...firstDevices.items,
          ...remainingDevicePages.flatMap((page) => page.items),
        ])
        setMaintenanceTypes(types)
      } catch (reason) {
        if (active) setError(errorMessage(reason, t('scheduleLoadError')))
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadPageData()
    return () => { active = false }
  }, [caller, canRead, reloadKey, t])

  const direction = getLanguageDirection(language)
  const filteredSchedules = useMemo(() => {
    const query = filters.search.trim().toLocaleLowerCase(getLanguageLocale(language))
    const today = getLocalDateString()

    return schedules.filter((schedule) => {
      if (filters.deviceId && schedule.device.id !== filters.deviceId) return false
      if (filters.departmentId && schedule.device.department_id !== filters.departmentId) return false
      if (filters.maintenanceTypeId && schedule.maintenance_type.id !== filters.maintenanceTypeId) return false
      if (query && !`${schedule.device.name} ${displayDeviceName(schedule.device.name, language)} ${schedule.device.device_code}`.toLocaleLowerCase(getLanguageLocale(language)).includes(query)) return false
      if (filters.status === 'active' && !schedule.is_active) return false
      if (filters.status === 'inactive' && schedule.is_active) return false
      if (filters.status === 'upcoming' && (!schedule.is_active || schedule.is_overdue || schedule.next_due_date <= today)) return false
      if (filters.status === 'overdue' && !schedule.is_overdue) return false
      if (filters.status === 'due_today' && (!schedule.is_active || schedule.next_due_date !== today)) return false
      return true
    })
  }, [filters, schedules, language])
  const hasActiveFilters = Object.values(filters).some((item) => item !== '' && item !== 'all')

  const retryLoad = useCallback(() => setReloadKey((key) => key + 1), [])

  function openCreateForm() {
    setEditingSchedule(null)
    setFormError(null)
    setFormOpen(true)
  }

  function openEditForm(schedule: MaintenanceScheduleResponse) {
    setEditingSchedule(schedule)
    setFormError(null)
    setFormOpen(true)
  }

  function clearFilters() {
    setFilters({ search: '', deviceId: '', departmentId: '', maintenanceTypeId: '', status: 'all' })
  }

  function closeForm() {
    if (saving) return
    setFormOpen(false)
    setEditingSchedule(null)
    setFormError(null)
  }

  async function submitSchedule(values: MaintenanceScheduleCreate | MaintenanceScheduleUpdate) {
    if (!caller || !canManage || saving) return
    setSaving(true)
    setFormError(null)
    setNotice(null)
    try {
      const saved = editingSchedule
        ? await maintenanceService.updateSchedule(editingSchedule.id, values as MaintenanceScheduleUpdate, caller)
        : await maintenanceService.createSchedule(values as MaintenanceScheduleCreate, caller)
      setSchedules((current) => {
        const exists = current.some((item) => item.id === saved.id)
        return (exists ? current.map((item) => item.id === saved.id ? saved : item) : [...current, saved])
          .sort((left, right) => left.next_due_date.localeCompare(right.next_due_date))
      })
      setNotice(language === 'ar' ? (editingSchedule ? 'تم تحديث جدول الصيانة بنجاح.' : 'تم إنشاء جدول الصيانة بنجاح.') : (editingSchedule ? 'Maintenance schedule updated successfully.' : 'Maintenance schedule created successfully.'))
      setFormOpen(false)
      setEditingSchedule(null)
    } catch (reason) {
      setFormError(errorMessage(reason, language === 'ar' ? 'تعذر حفظ جدول الصيانة.' : 'Could not save the maintenance schedule.'))
    } finally {
      setSaving(false)
    }
  }

  async function toggleSchedule(schedule: MaintenanceScheduleResponse) {
    if (!caller || !canManage || pendingScheduleId) return
    setPendingScheduleId(schedule.id)
    setError(null)
    setNotice(null)
    try {
      const saved = await maintenanceService.updateSchedule(
        schedule.id,
        { is_active: !schedule.is_active },
        caller,
      )
      setSchedules((current) => current.map((item) => item.id === saved.id ? saved : item))
      setNotice(language === 'ar' ? (schedule.is_active ? 'تم إيقاف الجدول بنجاح.' : 'تم تفعيل الجدول بنجاح.') : (schedule.is_active ? 'Schedule paused successfully.' : 'Schedule activated successfully.'))
    } catch (reason) {
      setError(errorMessage(reason, language === 'ar' ? 'تعذر تحديث حالة الجدول.' : 'Could not update the schedule status.'))
    } finally {
      setPendingScheduleId(null)
    }
  }

  if (!canRead) {
    return (
      <main dir={direction} className="mx-auto max-w-[1600px] rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">
        {t('schedulePermissionError')}
      </main>
    )
  }

  return (
    <main dir={direction} className="mx-auto min-h-full w-full max-w-[1600px] space-y-5 pb-10 text-slate-800">
      <PageHeader
        section={t('scheduleSection')}
        current={t('scheduleBreadcrumb')}
        title={t('scheduleTitle')}
        description={t('scheduleDescription')}
        actions={<div className="flex flex-wrap gap-2">
          <ReportButton type="preventive_schedule" title={text('تقرير الصيانة الوقائية والالتزام', 'Preventive maintenance and compliance')} excel filters={{ search: filters.search.trim(), device_id: filters.deviceId, department_id: filters.departmentId, maintenance_type_id: filters.maintenanceTypeId, schedule_state: filters.status === 'all' ? undefined : filters.status }} />
          {canManage && (
          <button
            type="button"
            onClick={openCreateForm}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-teal-700 px-4 text-sm font-semibold text-white transition hover:bg-teal-800"
          >
            <Plus size={18} aria-hidden="true" />
            {t('addSchedule')}
          </button>
          )}
        </div>}
      />

      {notice && <div role="status" aria-live="polite" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</div>}

      <MaintenanceScheduleFilters
        value={filters}
        devices={devices}
        maintenanceTypes={maintenanceTypes}
        onChange={setFilters}
        onReset={clearFilters}
      />

      <MaintenanceScheduleTable
        schedules={filteredSchedules}
        hasSchedules={schedules.length > 0}
        hasFilters={hasActiveFilters}
        loading={loading}
        error={error}
        canManage={canManage}
        pendingScheduleId={pendingScheduleId}
        onRetry={retryLoad}
        onClearFilters={clearFilters}
        onCreate={openCreateForm}
        onEdit={openEditForm}
        onToggle={toggleSchedule}
      />

      {formOpen && (
        <MaintenanceScheduleForm
          key={editingSchedule?.id ?? 'new-schedule'}
          schedule={editingSchedule}
          devices={devices}
          maintenanceTypes={maintenanceTypes}
          saving={saving}
          error={formError}
          onCancel={closeForm}
          onSubmit={submitSchedule}
        />
      )}
    </main>
  )

}

export default MaintenanceSchedulesPage
