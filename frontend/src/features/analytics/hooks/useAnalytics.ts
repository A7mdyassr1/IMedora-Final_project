import { useCallback, useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import {
  analyticsService,
  type AnalyticsCallerContext,
  type AnalyticsFilters,
  type AnalyticsSnapshot,
} from '../../../services/analytics.service'
import { canReadMaintenance } from '../../../utils/maintenancePermissions'
import { subscribeDomainEvents } from '../../../services/domainEvents'

export function useAnalytics(filters: AnalyticsFilters) {
  const { user } = useAuth()
  const { language, text } = useLanguage()

  const caller = useMemo<AnalyticsCallerContext | null>(
    () =>
      user
        ? {
            user_id: user.id,
            full_name: user.full_name,
            organization_id: user.organization_id,
            hospital_id: user.hospital_id,
            hospital_name: user.hospital_name,
            department_id: user.department_id,
            role: user.role,
          }
        : null,
    [user],
  )

  const canRead = Boolean(caller && canReadMaintenance(caller.role))

  const [state, setState] = useState<{
    key: string
    snapshot: AnalyticsSnapshot | null
    error: string | null
  } | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${filters.date_preset}:${filters.date_from ?? ''}:${filters.date_to ?? ''}:${filters.department_id ?? ''}:${language}:${reloadTick}`

  const loading = Boolean(caller && canRead) && state?.key !== requestKey
  const snapshot = state?.key === requestKey ? state.snapshot : null
  const error = state?.key === requestKey ? state.error : null

  const retry = useCallback(() => {
    setReloadTick((tick) => tick + 1)
  }, [])

  useEffect(() => {
    return subscribeDomainEvents(['devices', 'tickets', 'maintenance', 'inventory', 'risk', 'qa'], () => {
      setReloadTick((tick) => tick + 1)
    })
  }, [])

  useEffect(() => {
    if (!caller || !canRead) return
    let active = true

    analyticsService
      .getAnalyticsSnapshot(filters, caller, language)
      .then((data) => {
        if (!active) return
        setState({ key: requestKey, snapshot: data, error: null })
      })
      .catch((reason) => {
        if (!active) return
        const message =
          reason instanceof Error && reason.message
            ? reason.message
            : text('تعذر تحميل بيانات التقارير والتحليلات. يرجى المحاولة مرة أخرى.', 'Could not load analytics data. Please try again.')
        setState({ key: requestKey, snapshot: null, error: message })
      })

    return () => {
      active = false
    }
  }, [caller, canRead, filters, language, requestKey, text])

  return {
    caller,
    canRead,
    snapshot,
    loading,
    error,
    retry,
  }
}
