import { useCallback, useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../auth/context/AuthContext'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import { dashboardService, type DashboardCallerContext, type DashboardData } from '../../../services/dashboard.service'

export function useDashboard() {
  const { user } = useAuth()

  const caller = useMemo<DashboardCallerContext | null>(
    () =>
      user
        ? {
            user_id: user.id,
            full_name: user.full_name,
            organization_id: user.organization_id,
            hospital_id: user.hospital_id,
            department_id: user.department_id,
            role: user.role,
          }
        : null,
    [user],
  )

  const [state, setState] = useState<{
    key: string
    data: DashboardData | null
    error: Error | null
  } | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${reloadTick}`
  const isLoading = Boolean(caller) && state?.key !== requestKey
  const data = state?.key === requestKey ? state.data : null
  const error = state?.key === requestKey ? state.error : null

  const retry = useCallback(() => {
    setReloadTick((tick) => tick + 1)
  }, [])

  useEffect(() => {
    return subscribeDomainEvents(['devices', 'tickets', 'maintenance', 'risk'], () => {
      setReloadTick((tick) => tick + 1)
    })
  }, [])

  useEffect(() => {
    if (!caller) return
    let isActive = true

    dashboardService
      .getDashboardData(caller)
      .then((result) => {
        if (isActive) {
          setState({ key: requestKey, data: result, error: null })
        }
      })
      .catch((err) => {
        if (isActive) {
          setState({
            key: requestKey,
            data: null,
            error: err instanceof Error ? err : new Error('Unable to load dashboard data.'),
          })
        }
      })

    return () => {
      isActive = false
    }
  }, [caller, requestKey])

  return { data, isLoading, error, retry }
}
