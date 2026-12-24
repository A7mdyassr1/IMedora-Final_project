
import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  MapPin,
  RotateCcw,
  Search,
  SlidersHorizontal,
} from 'lucide-react'

import { useAuth } from '../../auth/context/AuthContext'
import { referenceService } from '../../../services/reference.service'
import type { CategoryResponse, ManufacturerResponse } from '../../../types/device.types'
import DeviceImage from '../components/DeviceImage'
import PageHeader from '../../../components/layout/PageHeader'
import { deviceService } from '../../../services/device.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import { hasPermission } from '../../../utils/permissions'
import { useLanguage } from '../../../locales/languageStore'
import { displayDepartmentName, displayDeviceCategory, displayDeviceName, displayLocation } from '../../../locales/displayLabels'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'

import type {
  Criticality,
  DeviceListParams,
  DevicePage,
  DeviceSortField,
  DeviceStatus,
} from '../../../types/device.types'

const statusStyles: Record<DeviceStatus, string> = {
  active: 'bg-emerald-50 text-emerald-700',
  under_maintenance: 'bg-amber-50 text-amber-700',
  out_of_service: 'bg-rose-50 text-rose-700',
  decommissioned: 'bg-slate-100 text-slate-500',
}

const sortOptions: { value: DeviceSortField; key: 'deviceNameSort' | 'deviceCodeSort' | 'deviceStatusSort' | 'criticalitySort' | 'registeredDateSort' | 'nextMaintenanceSort' }[] = [
  { value: 'name', key: 'deviceNameSort' },
  { value: 'device_code', key: 'deviceCodeSort' },
  { value: 'status', key: 'deviceStatusSort' },
  { value: 'criticality', key: 'criticalitySort' },
  { value: 'created_at', key: 'registeredDateSort' },
  { value: 'next_maintenance_due_date', key: 'nextMaintenanceSort' },
]
const EMPTY_DEVICES: DevicePage['items'] = []

// صور مؤقتة للعرض فقط، ولا تضيف أي حقول جديدة للـ Backend.
const selectStyle =
  'h-10 w-full appearance-none rounded-xl border border-slate-200 bg-white px-3 pe-9 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-600/10'

function SelectField({
  value,
  onChange,
  children,
}: {
  value: string
  onChange: (value: string) => void
  children: React.ReactNode
}) {
  return (
    <div className="relative min-w-0">
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={selectStyle}
      >
        {children}
      </select>

      <ChevronDown
        size={15}
        className="pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-slate-400"
      />
    </div>
  )
}

function DevicesPage() {
  const { language, t } = useLanguage()
  const navigate = useNavigate()
  const location = useLocation()
  const listNotice = (location.state as { notice?: string } | null)?.notice
  const { user } = useAuth()

  const canManageDevices = user
    ? hasPermission(user.role, 'manage_devices')
    : false

  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<DeviceStatus | ''>('')
  const [criticality, setCriticality] = useState<Criticality | ''>('')
  const [categoryId, setCategoryId] = useState('')
  const [manufacturerId, setManufacturerId] = useState('')
  const [selectedDepartment, setSelectedDepartment] = useState('')
  const [includeArchived, setIncludeArchived] = useState(false)
  const [catalog, setCatalog] = useState<{ categories: CategoryResponse[]; manufacturers: ManufacturerResponse[] }>({ categories: [], manufacturers: [] })
  useEffect(() => {
    let active = true
    Promise.all([referenceService.categories(), referenceService.manufacturers()])
      .then(([categories, manufacturers]) => { if (active) setCatalog({ categories, manufacturers }) })
      .catch(() => undefined) // the list still works without these two filters
    return () => { active = false }
  }, [])
  const [sort, setSort] = useState<DeviceSortField>('name')
  const [order, setOrder] = useState<'asc' | 'desc'>('asc')

  const [resultState, setResultState] = useState<{ key: string; result: DevicePage } | null>(null)
  const [errorState, setErrorState] = useState<{ key: string; message: string } | null>(null)
  const [domainTick, setDomainTick] = useState(0)
  const requestKey = JSON.stringify({ search, status, criticality, categoryId, manufacturerId, includeArchived, sort, order, role: user?.role, hospitalId: user?.hospital_id, locationKey: location.key, domainTick })
  const result = resultState?.key === requestKey ? resultState.result : null
  const error = errorState?.key === requestKey ? errorState.message : null
  const isLoading = !result && !error

  useEffect(() => {
    return subscribeDomainEvents(['devices', 'risk', 'maintenance'], () => {
      setDomainTick((tick) => tick + 1)
    })
  }, [])

  useEffect(() => {
    let isActive = true

    const params: DeviceListParams = {
      q: search.trim() || undefined,
      hospital_id: user?.hospital_id,
      status: status || undefined,
      criticality: criticality || undefined,
      category_id: categoryId || undefined,
      manufacturer_id: manufacturerId || undefined,
      include_archived: includeArchived,
      sort,
      order,
      page: 1,
      page_size: 100,
      is_admin: user?.role === 'admin',
    }

    void (async () => {
      try {
        const firstPage = await deviceService.listDevices(params)
        const items = [...firstPage.items]
        const pageCount = Math.ceil(firstPage.total / firstPage.page_size)
        for (let page = 2; page <= pageCount; page += 1) {
          const nextPage = await deviceService.listDevices({ ...params, page })
          items.push(...nextPage.items)
        }
        if (isActive) setResultState({ key: requestKey, result: { ...firstPage, items } })
      } catch (err) {
        if (isActive) {
          setErrorState({ key: requestKey, message: err instanceof Error ? err.message : (language === 'ar' ? 'تعذر تحميل بيانات الأجهزة.' : 'Could not load device data.') })
        }
      }
    })()

    return () => {
      isActive = false
    }
  }, [
    search,
    status,
    criticality,
    categoryId,
    manufacturerId,
    includeArchived,
    sort,
    order,
    user?.role,
    user?.hospital_id,
    location.key,
    requestKey,
    language,
  ])

  const devices = result?.items ?? EMPTY_DEVICES

  const departments = useMemo(() => {
    const groups = new Map<
      string,
      { id: string; name: string; count: number }
    >()

    devices.forEach((device) => {
      const existing = groups.get(device.department_id)

      if (existing) {
        existing.count += 1
      } else {
        groups.set(device.department_id, {
          id: device.department_id,
          name: device.department_name,
          count: 1,
        })
      }
    })

    return Array.from(groups.values()).sort((a, b) =>
      displayDepartmentName(a.name, language).localeCompare(displayDepartmentName(b.name, language), getLanguageLocale(language)),
    )
  }, [devices, language])

  const visibleDevices = selectedDepartment
    ? devices.filter(
        (device) => device.department_id === selectedDepartment,
      )
    : devices

  const selectedDepartmentName =
    departments.find((department) => department.id === selectedDepartment)
      ?.name ?? ''

  function resetFilters() {
    setSearch('')
    setStatus('')
    setCriticality('')
    setCategoryId('')
    setManufacturerId('')
    setIncludeArchived(false)
    setSort('name')
    setOrder('asc')
    setSelectedDepartment('')
  }

  const activeFiltersCount = [
    search.trim(),
    status,
    criticality,
    categoryId,
    manufacturerId,
    includeArchived ? 'archived' : '',
  ].filter(Boolean).length

  return (
    <main
      dir={getLanguageDirection(language)}
      className="mx-auto min-h-full w-full max-w-[1600px] space-y-6 pb-10 text-slate-800"
    >
      {listNotice && <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">{listNotice}</div>}
      <PageHeader
        section={t('navOperations')}
        current={t('devicesHeading')}
        title={t('devicesHeading')}
        description={t('devicesDescription')}
        actions={canManageDevices && (
          <button
            type="button"
            onClick={() => navigate('/devices/new')}
            title={t('addDeviceHint')}
            className="flex h-10 items-center gap-2 rounded-xl bg-teal-700 px-4 text-sm font-semibold text-white transition hover:bg-teal-800"
          >
            <span className="text-lg">+</span>
            {t('addDevice')}
          </button>
        )}
      />

      {/* Department filters */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              {t('browseDepartments')}
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              {t('chooseDepartmentHelp')}
            </p>
          </div>

          {selectedDepartment && (
            <button
              type="button"
              onClick={() => setSelectedDepartment('')}
              className="text-xs font-semibold text-teal-700 hover:text-teal-900"
            >
              {t('allDepartmentsButton')}
            </button>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setSelectedDepartment('')}
            className={`rounded-full border px-4 py-2.5 text-sm font-semibold transition ${
              !selectedDepartment
                ? 'border-teal-700 bg-teal-700 text-white shadow-sm'
                : 'border-slate-200 bg-white text-slate-600 hover:border-teal-300 hover:text-teal-700'
            }`}
          >
            {t('allDevices')}
          </button>

          {departments.map((department) => {
            const isSelected = selectedDepartment === department.id

            return (
              <button
                key={department.id}
                type="button"
                onClick={() =>
                  setSelectedDepartment(
                    isSelected ? '' : department.id,
                  )
                }
                className={`flex items-center gap-2 rounded-full border px-4 py-2.5 text-sm font-semibold transition ${
                  isSelected
                    ? 'border-teal-700 bg-teal-700 text-white shadow-sm'
                    : 'border-slate-200 bg-white text-slate-600 hover:border-teal-300 hover:text-teal-700'
                }`}
              >
                {displayDepartmentName(department.name, language)}
                <span
                  className={`text-xs ${
                    isSelected ? 'text-teal-100' : 'text-slate-400'
                  }`}
                >
                  {department.count}
                </span>
              </button>
            )
          })}
        </div>
      </section>

      {/* Search and filters */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <SlidersHorizontal size={17} className="text-teal-700" />
            <h2 className="text-sm font-bold text-slate-800">
              {t('deviceSearchFilter')}
            </h2>

            {activeFiltersCount > 0 && (
              <span className="rounded-full bg-teal-50 px-2 py-0.5 text-[11px] font-semibold text-teal-700">
                {activeFiltersCount} {t('activeFilters')}
              </span>
            )}
          </div>

          <button
            type="button"
            onClick={resetFilters}
            className="flex items-center gap-1.5 text-xs font-medium text-slate-500 transition hover:text-teal-700"
          >
            <RotateCcw size={13} />
            {t('resetFilters')}
          </button>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-12">
          <div className="relative sm:col-span-2 xl:col-span-4">
            <Search
              size={16}
              className="absolute start-3.5 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              type="search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value)
                setSelectedDepartment('')
              }}
              placeholder={t('deviceSearchPlaceholder')}
              className="h-10 w-full rounded-xl border border-slate-200 bg-slate-50 ps-10 pe-3 text-sm outline-none transition placeholder:text-slate-400 focus:border-teal-600 focus:bg-white"
            />
          </div>

          <div className="xl:col-span-2">
            <SelectField
              value={status}
              onChange={(value) => {
                setStatus(value as DeviceStatus | '')
                setSelectedDepartment('')
              }}
            >
              <option value="">{t('allDeviceStatuses')}</option>
              <option value="active">{t('deviceWorking')}</option>
              <option value="under_maintenance">{t('deviceUnderMaintenance')}</option>
              <option value="out_of_service">{t('deviceOutOfService')}</option>
              <option value="decommissioned">{t('deviceArchived')}</option>
            </SelectField>
          </div>

          <div className="xl:col-span-2">
            <SelectField
              value={criticality}
              onChange={(value) => {
                setCriticality(value as Criticality | '')
                setSelectedDepartment('')
              }}
            >
              <option value="">{t('allCriticality')}</option>
              <option value="low">{t('criticalityLow')}</option>
              <option value="medium">{t('criticalityMedium')}</option>
              <option value="high">{t('criticalityHigh')}</option>
              <option value="critical">{t('criticalityCritical')}</option>
            </SelectField>
          </div>

          <div className="xl:col-span-2">
            <SelectField
              value={categoryId}
              onChange={(value) => {
                setCategoryId(value)
                setSelectedDepartment('')
              }}
            >
              <option value="">{t('allCategories')}</option>
              {catalog.categories.map((category) => (
                <option key={category.id} value={category.id}>
                  {displayDeviceCategory(category.name, language)}
                </option>
              ))}
            </SelectField>
          </div>

          <div className="xl:col-span-2">
            <SelectField
              value={manufacturerId}
              onChange={(value) => {
                setManufacturerId(value)
                setSelectedDepartment('')
              }}
            >
              <option value="">{t('allManufacturers')}</option>
              {catalog.manufacturers.map((manufacturer) => (
                <option key={manufacturer.id} value={manufacturer.id}>
                  {manufacturer.name}
                </option>
              ))}
            </SelectField>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
          <div className="flex flex-wrap items-center gap-3">
            {user?.role === 'admin' && (
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-500">
                <input
                  type="checkbox"
                  checked={includeArchived}
                  onChange={(event) => {
                    setIncludeArchived(event.target.checked)
                    setSelectedDepartment('')
                  }}
                  className="h-4 w-4 accent-teal-700"
                />
                {t('showArchivedDevices')}
              </label>
            )}

            <div className="flex items-center gap-2">
              <span className="text-xs text-slate-400">{t('sortBy')}</span>

              <div className="w-40">
                <SelectField
                  value={sort}
                  onChange={(value) =>
                    setSort(value as DeviceSortField)
                  }
                >
                  {sortOptions.map((option) => (
                    <option key={option.value} value={option.value}>
                      {t(option.key)}
                    </option>
                  ))}
                </SelectField>
              </div>

              <button
                type="button"
                onClick={() =>
                  setOrder((current) =>
                    current === 'asc' ? 'desc' : 'asc',
                  )
                }
                title={order === 'asc' ? t('ascending') : t('descending')}
                className="flex h-10 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition hover:border-teal-300 hover:bg-teal-50 hover:text-teal-700"
              >
                {order === 'asc' ? (
                  <ArrowUp size={15} />
                ) : (
                  <ArrowDown size={15} />
                )}
                {order === 'asc' ? t('ascending') : t('descending')}
              </button>
            </div>
          </div>

          <span className="text-xs text-slate-400">
            {visibleDevices.length} {t('deviceCount')}
          </span>
        </div>
      </section>

      {/* Error */}
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

      {/* Loading */}
      {isLoading && (
        <div className="rounded-2xl border border-slate-200 bg-white py-16 text-center">
          <div className="mx-auto mb-3 h-8 w-8 animate-spin rounded-full border-2 border-teal-100 border-t-teal-700" />
          <p className="text-sm text-slate-500">
            {t('loadingDevices')}
          </p>
        </div>
      )}

      {/* Products */}
      {!isLoading && !error && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 className="text-lg font-bold text-slate-900">
                {selectedDepartmentName ? displayDepartmentName(selectedDepartmentName, language) : t('availableDevices')}
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                {selectedDepartment
                  ? t('devicesInDepartment')
                  : t('devicesRegistered')}
              </p>
            </div>

            <span className="text-xs text-slate-400">
              {visibleDevices.length} {t('deviceResults')}
            </span>
          </div>

          {visibleDevices.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-5 py-16 text-center">
              <Search
                size={30}
                className="mx-auto mb-3 text-slate-300"
              />
              <h3 className="font-semibold text-slate-700">
                {t('noMatchingDevices')}
              </h3>
              <p className="mt-1 text-sm text-slate-400">
                {t('tryOtherFilters')}
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {visibleDevices.map((device) => (
                <article
  key={device.id}
  onClick={() => navigate(`/devices/${device.id}`)}
  onKeyDown={(event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      navigate(`/devices/${device.id}`)
    }
  }}
  role="link"
  tabIndex={0}
              aria-label={language === 'ar' ? `عرض بروفايل ${displayDeviceName(device.name, language)}` : `View profile for ${displayDeviceName(device.name, language)}`}
  className="group cursor-pointer overflow-hidden rounded-2xl border border-slate-200 bg-white transition duration-200 hover:-translate-y-1 hover:border-teal-300 hover:shadow-lg focus:outline-none focus:ring-2 focus:ring-teal-600"
>
                  {/* Product image */}
                  <div className="relative flex h-56 items-center justify-center overflow-hidden bg-[#f7f9fa] p-5">
                    <DeviceImage modelName={device.model_name} alt={displayDeviceName(device.name, language)} className="h-full w-full object-contain transition duration-300 group-hover:scale-105" />
                    {device.is_archived && <span className="absolute start-3 top-3 rounded-full bg-slate-800/90 px-3 py-1 text-[11px] font-bold text-white">{t('deviceArchived')}</span>}

                    <span
                      className={`absolute end-3 top-3 rounded-full px-3 py-1 text-[11px] font-bold ${statusStyles[device.status]}`}
                    >
                      {device.status === 'active' ? t('deviceWorking') : device.status === 'under_maintenance' ? t('deviceUnderMaintenance') : device.status === 'out_of_service' ? t('deviceOutOfService') : t('deviceArchived')}
                    </span>

                    <span
                      dir="ltr"
                      className="absolute bottom-3 end-3 rounded-md border border-slate-200 bg-white/95 px-2.5 py-1 font-mono text-[11px] font-semibold text-slate-500"
                    >
                      {device.device_code}
                    </span>
                  </div>

                  {/* Product information */}
                  <div className="p-4">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-teal-700">
                        {displayDeviceCategory(device.category_name, language)}
                      </span>

                      <span className="text-[11px] text-slate-400">
                        {device.manufacturer_name}
                      </span>
                    </div>

                    <h3 className="min-h-12 text-base font-bold leading-6 text-slate-900">
                        {displayDeviceName(device.name, language)}
                    </h3>

                    <p className="mt-1 text-xs text-slate-400">
                      {device.model_name}
                    </p>

                    <div className="mt-4 flex items-center justify-between gap-2 border-t border-slate-100 pt-3">
                      <div className="flex min-w-0 items-center gap-1.5 text-xs text-slate-500">
                        <MapPin size={14} className="shrink-0 text-teal-700" />
                        <span className="truncate">
                          {device.location ? displayLocation(device.location, language) : t('locationNotSpecified')}
                        </span>
                      </div>

                      <span
                        className={`shrink-0 rounded-full px-2.5 py-1 text-[10px] font-semibold ${
                          device.criticality === 'critical'
                            ? 'bg-rose-50 text-rose-700'
                            : device.criticality === 'high'
                              ? 'bg-orange-50 text-orange-700'
                              : device.criticality === 'medium'
                                ? 'bg-sky-50 text-sky-700'
                                : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {device.criticality === 'low' ? t('criticalityLow') : device.criticality === 'medium' ? t('criticalityMedium') : device.criticality === 'high' ? t('criticalityHigh') : t('criticalityCritical')}
                      </span>
                    </div>

                    <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-3">
                      <span className="text-[11px] text-slate-400">
                        {t('serialNumber')}
                      </span>

                      <span
                        dir="ltr"
                        className="max-w-[65%] truncate font-mono text-[11px] font-medium text-slate-600"
                      >
                        {device.serial_number || t('notAvailable')}
                      </span>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}
    </main>
  )
}

export default DevicesPage
