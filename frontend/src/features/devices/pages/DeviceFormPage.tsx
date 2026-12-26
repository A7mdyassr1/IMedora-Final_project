import LoadingState from '../../../components/ui/loading-state'
import { useEffect, useState, type FormEvent } from 'react'
import { ArrowLeft, ArrowRight, Save } from 'lucide-react'
import { useNavigate, useParams } from 'react-router-dom'

import { useAuth } from '../../auth/context/AuthContext'
import { referenceService, type DepartmentOption, type LocationOption } from '../../../services/reference.service'
import type { DeviceModelResponse } from '../../../types/device.types'
import { deviceService } from '../../../services/device.service'
import type { Criticality, DeviceCreate, DeviceInputStatus, DeviceResponse, DeviceUpdate } from '../../../types/device.types'
import { hasPermission } from '../../../utils/permissions'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import {
  displayCriticality,
  displayDepartmentName,
  displayDeviceCategory,
  displayDeviceStatus,
  displayHospitalName,
  displayLocation,
} from '../../../locales/displayLabels'

type FormValues = {
  hospital_id: string; department_id: string; location_id: string; device_model_id: string
  device_code: string; name: string; serial_number: string; qr_identifier: string
  status: DeviceInputStatus; criticality: Criticality; installation_date: string; warranty_expiry: string
}

const initialValues: FormValues = {
  hospital_id: '', department_id: '', location_id: '', device_model_id: '', device_code: '', name: '',
  serial_number: '', qr_identifier: '', status: 'active', criticality: 'medium', installation_date: '', warranty_expiry: '',
}

const fieldClass = 'mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/10'
const INPUT_STATUSES: DeviceInputStatus[] = ['active', 'under_maintenance', 'out_of_service']
const CRITICALITIES: Criticality[] = ['low', 'medium', 'high', 'critical']

function serviceError(error: unknown, text: (ar: string, en: string) => string) {
  const message = error instanceof Error ? error.message : ''
  const messages: Record<string, string> = {
    'Device not found.': text('تعذر العثور على الجهاز.', 'Device not found.'),
    'Hospital does not exist in your organization.': text('المستشفى المحدد غير متاح.', 'The selected hospital does not exist in your organization.'),
    "Department does not belong to this device's hospital.": text('القسم المحدد لا يتبع المستشفى المختار.', "The selected department does not belong to this device's hospital."),
    "Location does not belong to this device's hospital.": text('الموقع المحدد لا يتبع المستشفى المختار.', "The selected location does not belong to this device's hospital."),
    'Device model does not exist.': text('الموديل المحدد غير متاح.', 'The selected device model does not exist.'),
    'Warranty expiry cannot be before installation date.': text('يجب أن يكون تاريخ انتهاء الضمان بعد تاريخ التركيب أو مساويًا له.', 'Warranty expiry cannot be before the installation date.'),
    'Device code already exists in this hospital.': text('رمز الجهاز مستخدم بالفعل في هذا المستشفى.', 'Device code already exists in this hospital.'),
    'QR identifier already exists.': text('معرّف QR مستخدم بالفعل.', 'QR identifier already exists.'),
    'Archived devices cannot be modified.': text('لا يمكن تعديل جهاز مؤرشف.', 'Archived devices cannot be modified.'),
  }
  return messages[message] ?? text('تعذر حفظ بيانات الجهاز. يرجى المحاولة مرة أخرى.', 'Could not save device details. Please try again.')
}

function DeviceFormPage() {
  const { deviceId } = useParams<{ deviceId: string }>()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const BackArrow = language === 'ar' ? ArrowRight : ArrowLeft

  const editing = Boolean(deviceId)
  const allowed = Boolean(user && hasPermission(user.role, 'manage_devices'))
  const [values, setValues] = useState<FormValues>(() => ({
    ...initialValues,
    hospital_id: user?.hospital_id ?? '',
  }))
  const [device, setDevice] = useState<DeviceResponse | null>(null)
  const [loading, setLoading] = useState(editing)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  useEffect(() => {
    if (!deviceId) return
    let active = true
    deviceService.getDeviceById(deviceId).then((item) => {
      if (!active) return
      if (user && (item.organization_id !== user.organization_id || item.hospital_id !== user.hospital_id)) {
        setError(text('الجهاز المحدد خارج نطاق مستشفاك.', 'The selected device is outside your hospital scope.'))
        return
      }
      setDevice(item)
      setValues({
        hospital_id: item.hospital_id, department_id: item.department_id, location_id: item.location_id ?? '',
        device_model_id: item.device_model_id, device_code: item.device_code, name: item.name,
        serial_number: item.serial_number ?? '', qr_identifier: item.qr_identifier,
        status: item.status === 'decommissioned' ? 'active' : item.status, criticality: item.criticality,
        installation_date: item.installation_date ?? '', warranty_expiry: item.warranty_expiry ?? '',
      })
    }).catch((reason: unknown) => {
      if (active) setError(serviceError(reason, text))
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [deviceId, user, text])

  const [options, setOptions] = useState<{ departments: DepartmentOption[]; locations: LocationOption[]; models: DeviceModelResponse[] }>({ departments: [], locations: [], models: [] })
  useEffect(() => {
    if (!allowed || !values.hospital_id) return
    let active = true
    Promise.all([referenceService.departments(values.hospital_id), referenceService.locations(values.hospital_id), referenceService.deviceModels()])
      .then(([departments, locations, models]) => { if (active) setOptions({ departments, locations, models }) })
      .catch(() => { if (active) setError(text('تعذر تحميل قوائم الأقسام والموديلات. أعد فتح الصفحة.', 'Could not load the department and model lists. Reopen this page.')) })
    return () => { active = false }
  }, [allowed, values.hospital_id, text])
  const { departments, locations, models } = options

  function change<K extends keyof FormValues>(key: K, value: FormValues[K]) {
    setValues((current) => key === 'hospital_id'
      ? { ...current, hospital_id: value as string, department_id: '', location_id: '' }
      : { ...current, [key]: value })
    setError('')
    setSuccess('')
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return
    const scopedHospitalId = editing ? values.hospital_id : (user?.hospital_id || values.hospital_id)
    if (!scopedHospitalId || !values.department_id || !values.device_model_id || !values.device_code.trim() || !values.name.trim()) {
      setError(text('يرجى تعبئة الحقول المطلوبة.', 'Please fill in all required fields.')); return
    }
    if (values.installation_date && values.warranty_expiry && values.warranty_expiry < values.installation_date) {
      setError(text('يجب أن يكون تاريخ انتهاء الضمان بعد تاريخ التركيب أو مساويًا له.', 'Warranty expiry must be on or after the installation date.')); return
    }
    setSaving(true); setError(''); setSuccess('')
    try {
      let saved: DeviceResponse
      if (editing && deviceId) {
        const update: DeviceUpdate = {
          department_id: values.department_id, location_id: values.location_id || null,
          device_model_id: values.device_model_id, device_code: values.device_code.trim(), name: values.name.trim(),
          serial_number: values.serial_number.trim() || null, qr_identifier: values.qr_identifier.trim() || undefined, status: values.status,
          criticality: values.criticality, installation_date: values.installation_date || null, warranty_expiry: values.warranty_expiry || null,
        }
        saved = await deviceService.updateDevice(deviceId, update)
      } else {
        const create: DeviceCreate = {
          hospital_id: scopedHospitalId, department_id: values.department_id, location_id: values.location_id || null,
          device_model_id: values.device_model_id, device_code: values.device_code.trim(), name: values.name.trim(),
          serial_number: values.serial_number.trim() || null, qr_identifier: values.qr_identifier.trim() || undefined,
          status: values.status, criticality: values.criticality,
          installation_date: values.installation_date || null, warranty_expiry: values.warranty_expiry || null,
        }
        saved = await deviceService.createDevice(create)
      }
      const noticeText = editing
        ? text('تم تحديث بيانات الجهاز بنجاح.', 'Device details updated successfully.')
        : text('تمت إضافة الجهاز بنجاح.', 'Device added successfully.')
      setSuccess(noticeText)
      navigate(`/devices/${saved.id}`, { replace: true, state: { notice: noticeText } })
    } catch (reason) {
      setError(serviceError(reason, text))
    } finally { setSaving(false) }
  }

  if (!allowed) return <main dir={direction} className="py-16 text-center text-sm text-slate-600">{text('ليس لديك صلاحية إدارة الأجهزة.', 'You do not have permission to manage devices.')}</main>
  if (loading) return <main dir={direction}><LoadingState variant="page" label={text('جارٍ تحميل بيانات الجهاز...', 'Loading device details...')} /></main>
  if (editing && device?.is_archived) {
    return (
      <main dir={direction} className="space-y-4 py-12 text-center">
        <p className="text-sm text-slate-600">{text('لا يمكن تعديل جهاز مؤرشف.', 'Archived devices cannot be edited.')}</p>
        <button type="button" onClick={() => navigate(`/devices/${device.id}`)} className="text-sm font-semibold text-teal-700">{text('العودة إلى ملف الجهاز', 'Back to device profile')}</button>
      </main>
    )
  }

  const input = (label: string, key: keyof FormValues, required = false, type = 'text', fieldDir?: 'ltr') => (
    <label className="block text-sm font-medium text-slate-700">{label}{required && <span className="ms-1 text-rose-600">*</span>}
      <input className={fieldClass} dir={fieldDir} type={type} required={required} value={values[key]} onChange={(event) => change(key, event.target.value as FormValues[typeof key])} />
    </label>
  )
  const select = (label: string, key: keyof FormValues, options: { id: string; name: string }[], required = false, placeholder = text('اختر', 'Select')) => (
    <label className="block text-sm font-medium text-slate-700">{label}{required && <span className="ms-1 text-rose-600">*</span>}
      <select className={fieldClass} required={required} value={values[key]} onChange={(event) => change(key, event.target.value as FormValues[typeof key])}>
        <option value="">{placeholder}</option>{options.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
      </select>
    </label>
  )

  const hospitalDisplay = editing ? (device?.hospital_name ?? '') : (user?.hospital_name ?? '')

  return (
    <main dir={direction} className="mx-auto max-w-4xl space-y-5 pb-10 text-slate-800">
      <button type="button" onClick={() => navigate(editing && deviceId ? `/devices/${deviceId}` : '/devices')} className="flex items-center gap-2 text-sm font-semibold text-slate-500 hover:text-teal-700"><BackArrow size={18} />{text('العودة', 'Back')}</button>
      <header><h1 className="text-2xl font-bold text-slate-900">{editing ? text('تعديل بيانات الجهاز', 'Edit device details') : text('إضافة جهاز', 'Add device')}</h1><p className="mt-1 text-sm text-slate-500">{text('أدخل بيانات الجهاز الأساسية ومعلومات موقعه.', 'Enter the device details and location information.')}</p></header>
      {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
      {success && <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">{success}</div>}
      {editing && !device && <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{error || text('تعذر العثور على الجهاز.', 'Device not found.')}</div>}
      {(device || !editing) && <form onSubmit={submit} className="space-y-5">
        <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5"><h2 className="mb-4 border-b border-slate-100 pb-3 font-bold">{text('موقع الجهاز', 'Device location')}</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="block text-sm font-medium text-slate-700">{text('المستشفى', 'Hospital')}<input className={`${fieldClass} bg-slate-50`} value={hospitalDisplay ? displayHospitalName(hospitalDisplay, language) : ''} readOnly /></label>
            {select(text('القسم', 'Department'), 'department_id', departments.map((d) => ({ id: d.id, name: displayDepartmentName(d.name, language) })), true)}
            {select(text('الموقع (اختياري)', 'Location (optional)'), 'location_id', locations.map((item) => ({ id: item.id, name: displayLocation(item.label ?? [item.building, item.floor, item.room].filter(Boolean).join(' - '), language) })))}
          </div>
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5"><h2 className="mb-4 border-b border-slate-100 pb-3 font-bold">{text('بيانات الجهاز', 'Device details')}</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {select(text('الموديل', 'Model'), 'device_model_id', models.map((item) => ({ id: item.id, name: `${item.name} — ${item.manufacturer_name} — ${displayDeviceCategory(item.category_name, language)}` })), true)}
            {input(text('رمز الجهاز', 'Device code'), 'device_code', true, 'text', 'ltr')}{input(text('اسم الجهاز', 'Device name'), 'name', true)}
            {input(text('الرقم التسلسلي (اختياري)', 'Serial number (optional)'), 'serial_number', false, 'text', 'ltr')}{input(text('معرّف QR (اختياري)', 'QR identifier (optional)'), 'qr_identifier', false, 'text', 'ltr')}
          </div>
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5"><h2 className="mb-4 border-b border-slate-100 pb-3 font-bold">{text('الحالة والتواريخ', 'Status and dates')}</h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="block text-sm font-medium text-slate-700">{text('الحالة', 'Status')}<select className={fieldClass} value={values.status} onChange={(event) => change('status', event.target.value as DeviceInputStatus)}>{INPUT_STATUSES.map((value) => <option key={value} value={value}>{displayDeviceStatus(value, language)}</option>)}</select></label>
            <label className="block text-sm font-medium text-slate-700">{text('الأهمية', 'Criticality')}<select className={fieldClass} value={values.criticality} onChange={(event) => change('criticality', event.target.value as Criticality)}>{CRITICALITIES.map((value) => <option key={value} value={value}>{displayCriticality(value, language)}</option>)}</select></label>
            {input(text('تاريخ التركيب (اختياري)', 'Installation date (optional)'), 'installation_date', false, 'date')}{input(text('انتهاء الضمان (اختياري)', 'Warranty expiry (optional)'), 'warranty_expiry', false, 'date')}
          </div>
        </section>
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-start">
          <button type="submit" disabled={saving || (editing && !device)} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-teal-700 px-5 text-sm font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-70"><Save size={16} />{saving ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ البيانات', 'Save device')}</button>
          <button type="button" disabled={saving} onClick={() => navigate(editing && deviceId ? `/devices/${deviceId}` : '/devices')} className="h-10 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-70">{text('إلغاء', 'Cancel')}</button>
        </div>
      </form>}
    </main>
  )
}

export default DeviceFormPage
