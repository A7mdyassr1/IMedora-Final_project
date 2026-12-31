import LoadingState from '../../../components/ui/loading-state'
import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Building2,
  CalendarDays,
  ClipboardList,
  Archive,
  MapPin,
  QrCode,
  Pencil,
  ShieldAlert,
  Wrench,
  ChevronLeft,
  ChevronRight,
  Eye,
  ClipboardCheck,
  ShieldCheck,
  BadgeCheck,
  Ticket as TicketIcon,
} from 'lucide-react'
import QrImage from '../components/QrImage'

import { deviceService } from '../../../services/device.service'
import { maintenanceService } from '../../../services/maintenance.service'
import { qualityAssuranceService } from '../../../services/qualityAssurance.service'
import { ticketService } from '../../../services/ticket.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import DeviceImage from '../components/DeviceImage'
import { useAuth } from '../../auth/context/AuthContext'
import { useAssistantDevice } from '../../ai-assistant/context/assistantStore'
import { lookup } from '../../../utils/lookup'
import { hasPermission } from '../../../utils/permissions'
import type { DeviceResponse } from '../../../types/device.types'
import type { MaintenanceCallerContext, MaintenanceRecordResponse } from '../../../types/maintenance.types'
import type { QARecord } from '../../../types/qualityAssurance.types'
import type { Ticket } from '../../../types/ticket.types'
import ReportButton from '../../../components/ui/ReportButton'
import { CoverageCard } from '../../contracts/components/Coverage'
import DevicePartsCostCard from '../../inventory/components/DevicePartsCostCard'
import { canCorrectMaintenanceRecord, canReadMaintenance } from '../../../utils/maintenancePermissions'
import MaintenanceRecordDetails from '../../maintenance/records/components/MaintenanceRecordDetails'
import EntityAttachmentsSection from '../../attachments/components/EntityAttachmentsSection'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import {
  displayCriticality,
  displayDemoMaintenanceText,
  displayDemoPersonName,
  displayDemoTicketText,
  displayDepartmentName,
  displayDeviceCategory,
  displayDeviceName,
  displayDeviceStatus,
  displayHospitalName,
  displayLocation,
  displayMaintenanceType,
  displayQAStatus,
  displayQAType,
  displayRiskLevel,
  displayTicketStatus,
} from '../../../locales/displayLabels'
import type { Language } from '../../../locales/translations'

const MAINTENANCE_HISTORY_PAGE_SIZE = 10

const statusStyles = {
  active: 'bg-emerald-50 text-emerald-700',
  under_maintenance: 'bg-amber-50 text-amber-700',
  out_of_service: 'bg-rose-50 text-rose-700',
  decommissioned: 'bg-slate-100 text-slate-600',
}

function formatDate(date: string | null, language: Language) {
  if (!date) return language === 'ar' ? 'غير محدد' : 'Not specified'

  return new Intl.DateTimeFormat(getLanguageLocale(language), {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(new Date(date))
}

function InfoItem({
  label,
  value,
  icon: Icon,
  dir,
}: {
  label: string
  value: string
  icon?: typeof MapPin
  dir?: 'ltr' | 'rtl'
}) {
  return (
    <div className="flex min-w-0 items-start gap-3 py-3">
      {Icon && (
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-teal-50 text-teal-700">
          <Icon size={18} />
        </div>
      )}
      <div className="min-w-0">
        <p className="text-xs text-slate-400">{label}</p>
        <p dir={dir} className="mt-1 break-words text-sm font-semibold text-slate-800">
          {value}
        </p>
      </div>
    </div>
  )
}

function DeviceProfilePage() {
  const { deviceId } = useParams<{ deviceId: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const { user } = useAuth()
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)
  const locale = getLanguageLocale(language)
  const BackArrow = language === 'ar' ? ArrowRight : ArrowLeft
  const PrevChevron = language === 'ar' ? ChevronRight : ChevronLeft
  const NextChevron = language === 'ar' ? ChevronLeft : ChevronRight

  const canManageDevices = Boolean(user && hasPermission(user.role, 'manage_devices'))
  const canReadDeviceMaintenance = Boolean(user && canReadMaintenance(user.role))
  const notice = (location.state as { notice?: string } | null)?.notice

  const [deviceResult, setDeviceResult] = useState<{ deviceId: string; device: DeviceResponse | null; error: string | null } | null>(null)
  const device = deviceResult && deviceResult.deviceId === deviceId ? deviceResult.device : null
  useAssistantDevice(device?.id, device?.name)
  const isLoading = Boolean(deviceId) && (!deviceResult || deviceResult.deviceId !== deviceId)
  const error = deviceResult && deviceResult.deviceId === deviceId ? deviceResult.error : null
  const [archiveError, setArchiveError] = useState('')
  const [confirmArchive, setConfirmArchive] = useState(false)
  const [archiving, setArchiving] = useState(false)
  const [maintenanceRecords, setMaintenanceRecords] = useState<MaintenanceRecordResponse[]>([])
  const [maintenanceRecordsTotal, setMaintenanceRecordsTotal] = useState(0)
  const [maintenanceRecordsContext, setMaintenanceRecordsContext] = useState<{ deviceId: string; page: number } | null>(null)
  const [maintenanceHistoryPageState, setMaintenanceHistoryPageState] = useState({ deviceId: '', page: 1 })
  const maintenanceRecordsPage = maintenanceHistoryPageState.deviceId === deviceId
    ? maintenanceHistoryPageState.page
    : 1
  const [maintenanceRecordsReloadKey, setMaintenanceRecordsReloadKey] = useState(0)
  const [maintenanceRecordsLoading, setMaintenanceRecordsLoading] = useState(true)
  const [maintenanceRecordsError, setMaintenanceRecordsError] = useState<string | null>(null)
  const [selectedMaintenanceRecord, setSelectedMaintenanceRecord] = useState<MaintenanceRecordResponse | null>(null)
  const [maintenanceRecordDetailsDeviceId, setMaintenanceRecordDetailsDeviceId] = useState<string | null>(null)
  const [maintenanceRecordDetailsLoading, setMaintenanceRecordDetailsLoading] = useState(false)
  const [maintenanceRecordDetailsError, setMaintenanceRecordDetailsError] = useState<string | null>(null)
  const [deviceQaRecords, setDeviceQaRecords] = useState<QARecord[]>([])
  const [deviceTickets, setDeviceTickets] = useState<Ticket[]>([])
  const [crossDomainReloadKey, setCrossDomainReloadKey] = useState(0)

  useEffect(() => {
    return subscribeDomainEvents(['devices', 'maintenance', 'risk', 'qa', 'tickets'], () => {
      setCrossDomainReloadKey((key) => key + 1)
      setMaintenanceRecordsReloadKey((key) => key + 1)
    })
  }, [])

  useEffect(() => {
    if (!deviceId || !user) return
    let active = true

    const ticketCaller = {
      user_id: user.id,
      full_name: user.full_name,
      organization_id: user.organization_id,
      hospital_id: user.hospital_id,
      department_id: user.department_id,
      role: user.role,
    }
    ticketService
      .listTickets({ device_id: deviceId, hospital_id: user.hospital_id, page: 1, page_size: 5 }, ticketCaller)
      .then((res) => {
        if (active) setDeviceTickets(res.items)
      })
      .catch(() => {
        if (active) setDeviceTickets([])
      })

    if (canReadDeviceMaintenance) {
      qualityAssuranceService
        .listDeviceHistory(deviceId, 1, 5, undefined, {
          user_id: user.id,
          full_name: user.full_name,
          organization_id: user.organization_id,
          hospital_id: user.hospital_id,
          role: user.role,
        })
        .then((res) => {
          if (active) setDeviceQaRecords(res.items)
        })
        .catch(() => {
          if (active) setDeviceQaRecords([])
        })
    }

    return () => {
      active = false
    }
  }, [deviceId, user, canReadDeviceMaintenance, crossDomainReloadKey])

  useEffect(() => {
    if (!deviceId || !user || !canReadDeviceMaintenance) {
      return
    }

    let isActive = true
    const caller: MaintenanceCallerContext = {
      user_id: user.id,
      full_name: user.full_name,
      organization_id: user.organization_id,
      hospital_id: user.hospital_id,
      role: user.role,
    }

    async function loadMaintenanceRecords() {
      setMaintenanceRecordsLoading(true)
      setMaintenanceRecordsError(null)
      try {
        const result = await maintenanceService.listDeviceRecords(
          deviceId!,
          maintenanceRecordsPage,
          MAINTENANCE_HISTORY_PAGE_SIZE,
          undefined,
          caller,
        )
        if (!isActive) return
        setMaintenanceRecords(result.items)
        setMaintenanceRecordsTotal(result.total)
        setMaintenanceRecordsContext({ deviceId: deviceId!, page: maintenanceRecordsPage })
      } catch (reason) {
        if (!isActive) return
        setMaintenanceRecords([])
        setMaintenanceRecordsTotal(0)
        setMaintenanceRecordsError(
          reason instanceof Error ? reason.message : text('تعذر تحميل سجل صيانة الجهاز.', 'Could not load device maintenance history.'),
        )
      } finally {
        if (isActive) setMaintenanceRecordsLoading(false)
      }
    }

    void loadMaintenanceRecords()
    return () => { isActive = false }
  }, [deviceId, user, canReadDeviceMaintenance, maintenanceRecordsPage, maintenanceRecordsReloadKey, text])

  async function openMaintenanceRecord(recordId: string) {
    if (!user || !canReadDeviceMaintenance) return
    setMaintenanceRecordDetailsDeviceId(deviceId ?? null)
    setSelectedMaintenanceRecord(null)
    setMaintenanceRecordDetailsError(null)
    setMaintenanceRecordDetailsLoading(true)
    try {
      const caller: MaintenanceCallerContext = {
        user_id: user.id,
        full_name: user.full_name,
        organization_id: user.organization_id,
        hospital_id: user.hospital_id,
        role: user.role,
      }
      const record = await maintenanceService.getRecord(recordId, caller)
      if (record.device.id !== deviceId) {
        throw new Error('Maintenance record not found.')
      }
      setSelectedMaintenanceRecord(record)
    } catch (reason) {
      setMaintenanceRecordDetailsError(
        reason instanceof Error ? reason.message : text('تعذر تحميل تفاصيل سجل الصيانة.', 'Could not load maintenance record details.'),
      )
    } finally {
      setMaintenanceRecordDetailsLoading(false)
    }
  }

  const maintenanceRecordsTotalPages = Math.max(
    1,
    Math.ceil(maintenanceRecordsTotal / MAINTENANCE_HISTORY_PAGE_SIZE),
  )
  const maintenanceRecordsMatchCurrentPage = Boolean(
    maintenanceRecordsContext &&
    maintenanceRecordsContext.deviceId === deviceId &&
    maintenanceRecordsContext.page === maintenanceRecordsPage,
  )

  async function archiveDevice() {
    if (!deviceId || archiving) return
    setArchiving(true)
    setArchiveError('')
    try {
      await deviceService.archiveDevice(deviceId)
      navigate('/devices', {
        replace: true,
        state: {
          notice: text(
            'تمت أرشفة الجهاز بنجاح. يمكنك العثور عليه ضمن الأجهزة المؤرشفة.',
            'Device archived successfully. You can find it under archived devices.',
          ),
        },
      })
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : ''
      setArchiveError(
        message === 'Device not found.'
          ? text('تعذر العثور على الجهاز.', 'Device not found.')
          : text('تعذر أرشفة الجهاز. يرجى المحاولة مرة أخرى.', 'Could not archive the device. Please try again.'),
      )
      setConfirmArchive(false)
    } finally {
      setArchiving(false)
    }
  }

  useEffect(() => {
    let isActive = true

    if (!deviceId) return

    void deviceService
      .getDeviceById(deviceId)
      .then((data) => {
        if (!isActive) return
        if (user && (data.organization_id !== user.organization_id || data.hospital_id !== user.hospital_id)) {
          setDeviceResult({ deviceId, device: null, error: text('الجهاز غير متاح ضمن نطاق مستشفاك.', 'This device is not available within your hospital scope.') })
          return
        }
        setDeviceResult({ deviceId, device: data, error: null })
      })
      .catch((err: unknown) => {
        if (isActive) {
          const message = err instanceof Error ? err.message : ''
          setDeviceResult({
            deviceId,
            device: null,
            error: message === 'Device not found.'
              ? text('الجهاز غير موجود.', 'Device not found.')
              : message || text('تعذر تحميل بيانات الجهاز.', 'Could not load device details.'),
          })
        }
      })

    return () => {
      isActive = false
    }
  }, [deviceId, user, crossDomainReloadKey, text])

  if (deviceId && isLoading) {
    return (
      <main dir={direction}>
        <LoadingState variant="page" label={text('جارٍ تحميل بيانات الجهاز...', 'Loading device details...')} />
      </main>
    )
  }

  if (!deviceId || error || !device) {
    return (
      <main dir={direction} className="space-y-5">
        <button
          type="button"
          onClick={() => navigate('/devices')}
          className="flex items-center gap-2 text-sm font-semibold text-teal-700"
        >
          <BackArrow size={18} />
          {text('العودة للأجهزة', 'Back to devices')}
        </button>

        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-700">
          {!deviceId ? text('معرّف الجهاز غير صحيح.', 'Invalid device ID.') : error || text('الجهاز غير موجود.', 'Device not found.')}
        </div>
      </main>
    )
  }

  if (device.is_archived && user?.role !== 'admin') {
    return (
      <main dir={direction} className="space-y-5">
        <button
          type="button"
          onClick={() => navigate('/devices', { replace: true })}
          className="flex items-center gap-2 text-sm font-semibold text-teal-700"
        >
          <BackArrow size={18} />
          {text('العودة إلى الأجهزة', 'Back to devices')}
        </button>
        <div role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-700">
          {text('لا تملك صلاحية عرض الأجهزة المؤرشفة.', 'You do not have permission to view archived devices.')}
        </div>
      </main>
    )
  }

  const localizedDeviceName = displayDeviceName(device.name, language)
  const localizedCategoryName = displayDeviceCategory(device.category_name, language)

  return (
    <main dir={direction} className="space-y-6 pb-10 text-slate-800">
      {notice && <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">{notice}</div>}
      <button
        type="button"
        onClick={() => navigate('/devices')}
        className="flex items-center gap-2 text-sm font-semibold text-slate-500 transition hover:text-teal-700"
      >
        <BackArrow size={18} />
        {text('العودة إلى الأجهزة', 'Back to devices')}
      </button>

      {/* Device heading */}
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="flex flex-col gap-5 p-5 sm:flex-row sm:items-center sm:p-7">
          <div className="h-36 w-full shrink-0 overflow-hidden rounded-2xl bg-slate-50 sm:w-44">
            <DeviceImage modelName={device.model_name} alt={localizedDeviceName} className="h-full w-full object-contain p-2" />
          </div>

          <div className="min-w-0 flex-1">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <span className={`rounded-full px-3 py-1 text-xs font-bold ${lookup(statusStyles, device.status, 'device status') ?? 'bg-slate-100 text-slate-600'}`}>
                {displayDeviceStatus(device.status, language)}
              </span>
              <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-600">
                {localizedCategoryName}
              </span>
            </div>

            <h1 className="text-2xl font-bold text-slate-900">
              {localizedDeviceName}
            </h1>

            <p className="mt-2 text-sm text-slate-500">
              {device.manufacturer_name} · {device.model_name}
            </p>

            <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-slate-400">
              <span dir="ltr" className="font-mono">
                {device.device_code}
              </span>
              <span className="flex items-center gap-1">
                <MapPin size={14} />
                {device.location ? displayLocation(device.location, language) : t('locationNotSpecified')}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2"><ReportButton type="device_history" title={text('السجل الكامل للجهاز', 'Full device history')} period excel filters={{ device_id: device.id }} />{canManageDevices && !device.is_archived && <button type="button" onClick={() => navigate(`/devices/${device.id}/edit`)} className="inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-700 transition hover:border-teal-300 hover:text-teal-700"><Pencil size={16} />{text('تعديل الجهاز', 'Edit device')}</button>}</div>
        </div>
      </section>

      {canManageDevices && !device.is_archived && <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => setConfirmArchive(true)} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-rose-200 px-4 text-sm font-semibold text-rose-700 transition hover:bg-rose-50"><Archive size={16} />{text('أرشفة الجهاز', 'Archive device')}</button>
      </div>}
      {archiveError && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{archiveError}</div>}
      {confirmArchive && <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
        <section role="dialog" aria-modal="true" aria-labelledby="archive-title" dir={direction} className="w-full max-w-md rounded-2xl bg-white p-5 shadow-xl">
          <h2 id="archive-title" className="text-lg font-bold text-slate-900">{text('تأكيد أرشفة الجهاز', 'Confirm device archival')}</h2>
          <p className="mt-2 text-sm leading-6 text-slate-600">{text('ستزيل الأرشفة الجهاز من قائمة الأجهزة النشطة مع الاحتفاظ بسجله وبياناته. يمكن للمسؤولين عرضه ضمن الأجهزة المؤرشفة.', 'Archiving removes the device from the active devices list while preserving its history and records. Administrators can view it under archived devices.')}</p>
          <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-start">
            <button type="button" disabled={archiving} onClick={() => setConfirmArchive(false)} className="h-10 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 disabled:opacity-70">{t('cancel')}</button>
            <button type="button" disabled={archiving} onClick={() => void archiveDevice()} className="h-10 rounded-lg bg-rose-700 px-4 text-sm font-semibold text-white disabled:opacity-70">{archiving ? text('جارٍ الأرشفة...', 'Archiving...') : text('تأكيد الأرشفة', 'Confirm archive')}</button>
          </div>
        </section>
      </div>}

      {canReadDeviceMaintenance && <CoverageCard deviceId={device.id} title={text('عقد الصيانة الحالي', 'Current maintenance contract')} />}
      {user && canCorrectMaintenanceRecord(user.role) && <DevicePartsCostCard deviceId={device.id} />}

      {/* Summary cards */}
      <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <div className="flex items-center gap-2 text-slate-400">
            <Activity size={18} />
            <span className="text-xs">{text('حالة التشغيل', 'Operational status')}</span>
          </div>
          <p className="mt-3 font-bold text-slate-800">
            {displayDeviceStatus(device.status, language)}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <div className="flex items-center gap-2 text-slate-400">
            <ShieldAlert size={18} />
            <span className="text-xs">{text('مستوى الأهمية', 'Criticality')}</span>
          </div>
          <p className="mt-3 font-bold text-slate-800">
            {displayCriticality(device.criticality, language)}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <div className="flex items-center gap-2 text-slate-400">
            <Wrench size={18} />
            <span className="text-xs">{text('مستوى الخطورة', 'Risk level')}</span>
          </div>
          <p className="mt-3 font-bold text-slate-800">
            {device.current_risk_level
              ? displayRiskLevel(device.current_risk_level, language)
              : text('غير محدد', 'Not assessed')}
          </p>
        </div>
      </section>

      {user && ['admin', 'biomedical_engineer', 'technician'].includes(user.role) && <section className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:flex-row sm:items-center sm:justify-between sm:p-5">
        <div className="flex min-w-0 items-start gap-3"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-teal-50 text-teal-800"><ShieldCheck size={18} aria-hidden="true" /></span><div><h2 className="font-bold text-[#173b50]">{text('تقييمات مخاطر الجهاز', 'Device risk assessments')}</h2><p className="mt-1 text-xs leading-5 text-slate-500">{text('عرض سجل التقييمات المرتبط بهذا الجهاز ومستوى الخطورة الحالي.', 'View risk assessment history and the current risk level for this device.')}</p></div></div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Link to={`/risk-management/devices/${encodeURIComponent(device.id)}`} className="inline-flex min-h-10 items-center justify-center rounded-lg border border-slate-200 px-3 text-xs font-bold text-[#173b50] hover:bg-slate-50">{text('عرض سجل المخاطر', 'View risk history')}</Link>
          {canManageDevices && !device.is_archived && <Link to={`/risk-management/assessments/new?deviceId=${encodeURIComponent(device.id)}`} className="inline-flex min-h-10 items-center justify-center rounded-lg bg-[#117d64] px-3 text-xs font-bold text-white hover:bg-[#0e7560]">{text('تسجيل تقييم جديد', 'New assessment')}</Link>}
        </div>
      </section>}

      {/* Details */}
      <section className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2 border-b border-slate-100 pb-4">
            <ClipboardList size={18} className="text-teal-700" />
            <h2 className="font-bold text-slate-900">{text('بيانات الجهاز', 'Device specifications')}</h2>
          </div>

          <div className="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
            <InfoItem label={text('اسم الجهاز', 'Device name')} value={localizedDeviceName} />
            <InfoItem label={text('رمز الجهاز', 'Device code')} value={device.device_code} dir="ltr" />
            <InfoItem label={text('الشركة المصنعة', 'Manufacturer')} value={device.manufacturer_name} />
            <InfoItem label={text('الموديل', 'Model')} value={device.model_name} />
            <InfoItem label={text('الفئة', 'Category')} value={localizedCategoryName} />
            <InfoItem label={t('serialNumber')} value={device.serial_number || t('notAvailable')} dir={device.serial_number ? 'ltr' : undefined} />
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2 border-b border-slate-100 pb-4">
            <Building2 size={18} className="text-teal-700" />
            <h2 className="font-bold text-slate-900">{text('موقع الجهاز', 'Device location')}</h2>
          </div>

          <div className="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
            <InfoItem label={text('المستشفى', 'Hospital')} value={displayHospitalName(device.hospital_name, language)} />
            <InfoItem label={t('department')} value={displayDepartmentName(device.department_name, language)} />
            <InfoItem label={text('الموقع التفصيلي', 'Detailed location')} value={device.location ? displayLocation(device.location, language) : text('غير محدد', 'Not specified')} icon={MapPin} />
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2 border-b border-slate-100 pb-4">
            <CalendarDays size={18} className="text-teal-700" />
            <h2 className="font-bold text-slate-900">{text('التواريخ والصيانة', 'Dates and maintenance')}</h2>
          </div>

          <div className="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
            <InfoItem label={text('تاريخ التركيب', 'Installation date')} value={formatDate(device.installation_date, language)} />
            <InfoItem label={text('انتهاء الضمان', 'Warranty expiry')} value={formatDate(device.warranty_expiry, language)} />
            <InfoItem label={text('الصيانة القادمة', 'Next maintenance due')} value={formatDate(device.next_maintenance_due_date, language)} />
            <InfoItem label={text('تاريخ التسجيل', 'Registration date')} value={formatDate(device.created_at, language)} />
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2 border-b border-slate-100 pb-4">
            <QrCode size={18} className="text-teal-700" />
            <h2 className="font-bold text-slate-900">{text('رمز تعريف الجهاز', 'Device QR identifier')}</h2>
          </div>

          <div className="flex flex-col items-center justify-center rounded-xl bg-slate-50 px-4 py-8">
            <QrImage value={device.qr_identifier} label={text('رمز QR للجهاز', 'QR code of the device')} />
            <p className="mt-4 text-xs text-slate-400">{text('معرّف QR', 'QR ID')}</p>
            <p dir="ltr" className="mt-1 font-mono text-sm font-bold text-slate-800">
              {device.qr_identifier}
            </p>
          </div>
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white" dir={direction} aria-labelledby="device-maintenance-history-title">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
          <div className="flex items-center gap-2">
            <span className="grid h-9 w-9 place-items-center rounded-lg bg-teal-50 text-teal-700">
              <ClipboardCheck size={18} aria-hidden="true" />
            </span>
            <div>
              <h2 id="device-maintenance-history-title" className="font-bold text-slate-900">{text('سجل صيانة الجهاز', 'Device maintenance history')}</h2>
              <p className="mt-0.5 text-xs text-slate-500">{text('الأعمال المسجلة لهذا الجهاز فقط.', 'Service records logged for this device only.')}</p>
            </div>
          </div>
          {!maintenanceRecordsLoading && maintenanceRecordsMatchCurrentPage && !maintenanceRecordsError && canReadDeviceMaintenance && (
            <span className="rounded-full bg-slate-100 px-3 py-1.5 text-xs font-semibold tabular-nums text-slate-600">
              {language === 'ar' ? `${maintenanceRecordsTotal} سجل` : `${maintenanceRecordsTotal} records`}
            </span>
          )}
        </div>

        {!canReadDeviceMaintenance ? (
          <p className="p-5 text-sm text-amber-800">{text('لا تملك صلاحية الاطلاع على سجلات الصيانة.', 'You do not have permission to view maintenance records.')}</p>
        ) : maintenanceRecordsLoading || !maintenanceRecordsMatchCurrentPage ? (
          <LoadingState label={text('جارٍ تحميل سجل الصيانة...', 'Loading maintenance history...')} />
        ) : maintenanceRecordsError ? (
          <div className="flex flex-col items-center gap-3 p-8 text-center">
            <p role="alert" className="text-sm text-rose-700">{text('تعذر تحميل سجل صيانة الجهاز.', 'Could not load device maintenance history.')}</p>
            <button type="button" onClick={() => setMaintenanceRecordsReloadKey((key) => key + 1)} className="text-sm font-semibold text-teal-700 hover:underline">
              {t('retry')}
            </button>
          </div>
        ) : maintenanceRecords.length === 0 ? (
          <div className="p-8 text-center">
            <p className="font-semibold text-slate-800">{text('لا توجد سجلات صيانة لهذا الجهاز', 'No maintenance records for this device')}</p>
            <p className="mt-1 text-sm text-slate-500">{text('ستظهر هنا عند تسجيل أعمال صيانة على الجهاز.', 'Maintenance work performed on this device will appear here.')}</p>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-start text-sm">
                <thead className="bg-slate-50 text-xs font-semibold text-slate-500">
                  <tr>
                    <th scope="col" className="px-4 py-3">{text('تاريخ التنفيذ', 'Date performed')}</th>
                    <th scope="col" className="px-4 py-3">{t('maintenanceType')}</th>
                    <th scope="col" className="px-4 py-3">{text('منفذ الصيانة', 'Performed by')}</th>
                    <th scope="col" className="px-4 py-3">{text('وصف العمل', 'Work description')}</th>
                    <th scope="col" className="px-4 py-3">{text('التفاصيل', 'Details')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {maintenanceRecords.map((record) => {
                    const workText = displayDemoMaintenanceText(record.description, language)
                    return (
                      <tr key={record.id} className="transition-colors hover:bg-teal-50/30">
                        <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                          {new Date(record.performed_at).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' })}
                        </td>
                        <td className="px-4 py-3 font-medium text-slate-700">{displayMaintenanceType(record.maintenance_type.name, language)}</td>
                        <td className="px-4 py-3 text-slate-700">{displayDemoPersonName(record.performed_by.name, language)}</td>
                        <td className="max-w-[320px] px-4 py-3">
                          <p className="truncate text-slate-600" title={workText}>{workText}</p>
                        </td>
                        <td className="px-4 py-3">
                          <button type="button" onClick={() => void openMaintenanceRecord(record.id)} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-700 transition hover:border-teal-300 hover:bg-teal-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-600">
                            <Eye size={14} aria-hidden="true" />{text('عرض', 'View')}
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            {maintenanceRecordsTotalPages > 1 && (
              <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3">
                <button type="button" onClick={() => setMaintenanceHistoryPageState({ deviceId: deviceId ?? '', page: Math.max(1, maintenanceRecordsPage - 1) })} disabled={maintenanceRecordsPage <= 1 || maintenanceRecordsLoading} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-600 disabled:opacity-70">
                  <PrevChevron size={16} aria-hidden="true" />{text('السابق', 'Previous')}
                </button>
                <span aria-live="polite" className="text-xs text-slate-600">{text(`صفحة ${maintenanceRecordsPage} من ${maintenanceRecordsTotalPages}`, `Page ${maintenanceRecordsPage} of ${maintenanceRecordsTotalPages}`)}</span>
                <button type="button" onClick={() => setMaintenanceHistoryPageState({ deviceId: deviceId ?? '', page: Math.min(maintenanceRecordsTotalPages, maintenanceRecordsPage + 1) })} disabled={maintenanceRecordsPage >= maintenanceRecordsTotalPages || maintenanceRecordsLoading} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-600 disabled:opacity-70">
                  {text('التالي', 'Next')}<NextChevron size={16} aria-hidden="true" />
                </button>
              </div>
            )}
          </>
        )}
      </section>

      {maintenanceRecordDetailsDeviceId === deviceId && (maintenanceRecordDetailsLoading || maintenanceRecordDetailsError || selectedMaintenanceRecord) && (
        <MaintenanceRecordDetails
          record={selectedMaintenanceRecord}
          loading={maintenanceRecordDetailsLoading}
          error={maintenanceRecordDetailsError}
          canCorrect={false}
          onClose={() => {
            setMaintenanceRecordDetailsDeviceId(null)
            setSelectedMaintenanceRecord(null)
            setMaintenanceRecordDetailsError(null)
          }}
          onEdit={() => undefined}
        />
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white p-4 sm:p-5" dir={direction} aria-label={text('بلاغات الجهاز', 'Device tickets')}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <span className="grid h-9 w-9 place-items-center rounded-lg bg-sky-50 text-sky-700">
              <TicketIcon size={18} aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-bold text-slate-900">{text('بلاغات الجهاز المرتبطة', 'Related device tickets')}</h2>
              <p className="mt-0.5 text-xs text-slate-500">{text('أحدث البلاغات المسجلة على هذا الجهاز ضمن نطاق صلاحيتك.', 'Latest tickets recorded for this device within your scope.')}</p>
            </div>
          </div>
          <Link to="/tickets" className="text-xs font-bold text-[#0e7560] hover:underline">{text('عرض كل البلاغات', 'View all tickets')}</Link>
        </div>
        {deviceTickets.length === 0 ? (
          <p className="rounded-lg bg-slate-50 px-3 py-4 text-center text-sm text-slate-500">{text('لا توجد بلاغات مسجلة لهذا الجهاز.', 'No tickets recorded for this device.')}</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {deviceTickets.map((ticket) => (
              <li key={ticket.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <Link to={`/tickets/${encodeURIComponent(ticket.id)}`} className="font-bold text-[#173b50] hover:text-[#0e7560] hover:underline">
                    {ticket.number}
                  </Link>
                  <p className="mt-0.5 truncate text-xs text-slate-600">{displayDemoTicketText(ticket.description, language)}</p>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-bold text-slate-700">
                  {displayTicketStatus(ticket.status, language)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {canReadDeviceMaintenance && (
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white p-4 sm:p-5" dir={direction} aria-label={text('ضمان الجودة للجهاز', 'Device quality assurance')}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <span className="grid h-9 w-9 place-items-center rounded-lg bg-emerald-50 text-emerald-700">
                <BadgeCheck size={18} aria-hidden="true" />
              </span>
              <div>
                <h2 className="font-bold text-slate-900">{text('سجل ضمان الجودة للجهاز', 'Device QA history')}</h2>
                <p className="mt-0.5 text-xs text-slate-500">{text('أحدث فحوصات المعايرة والامتثال لهذا الجهاز.', 'Latest inspection, calibration, and compliance checks for this device.')}</p>
              </div>
            </div>
            {canManageDevices && !device.is_archived && (
              <Link to={`/quality-assurance/records/new?deviceId=${encodeURIComponent(device.id)}`} className="inline-flex h-9 items-center rounded-lg bg-[#117d64] px-3 text-xs font-bold text-white hover:bg-[#0e7560]">
                {text('تسجيل فحص جديد', 'Log new check')}
              </Link>
            )}
          </div>
          {deviceQaRecords.length === 0 ? (
            <p className="rounded-lg bg-slate-50 px-3 py-4 text-center text-sm text-slate-500">{text('لا توجد سجلات ضمان جودة مسجلة لهذا الجهاز.', 'No quality assurance records for this device.')}</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {deviceQaRecords.map((qa) => (
                <li key={qa.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <Link to={`/quality-assurance/records/${encodeURIComponent(qa.id)}`} className="font-bold text-[#173b50] hover:text-[#0e7560] hover:underline">
                      {displayQAType(qa.record_type, language)} — {formatDate(qa.performed_at, language)}
                    </Link>
                    {qa.next_due_date && <p className="mt-0.5 text-xs text-slate-500">{text('الموعد القادم:', 'Next due:')} {formatDate(qa.next_due_date, language)}</p>}
                  </div>
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-bold text-slate-700">
                    {displayQAStatus(qa.status, language)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <EntityAttachmentsSection
        parentType="device"
        parentId={device.id}
        canUpload={canManageDevices && !device.is_archived}
        title={text('مرفقات الجهاز', 'Device attachments')}
      />
    </main>
  )
}

export default DeviceProfilePage
