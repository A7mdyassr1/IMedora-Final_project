import { useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../../auth/context/AuthContext'
import { maintenanceService } from '../../../../services/maintenance.service'
import { subscribeDomainEvents } from '../../../../services/domainEvents'
import type {
  MaintenanceCallerContext,
  MaintenanceScheduleResponse,
} from '../../../../types/maintenance.types'
import { useLanguage } from '../../../../locales/languageStore'
import { getLocalDateString } from '../utils/maintenanceDate'
import DueMaintenance from './DueMaintenance'
import MaintenanceSummary from './MaintenanceSummary'
import OverdueMaintenance from './OverdueMaintenance'
import RecentMaintenanceRecords from './RecentMaintenanceRecords'
import UpcomingMaintenance from './UpcomingMaintenance'

const EMPTY_SCHEDULES: MaintenanceScheduleResponse[] = []

function MaintenanceOverview() {
  const { user } = useAuth()
  const { text } = useLanguage()
  const [scheduleResult, setScheduleResult] = useState<{ key: string; schedules: MaintenanceScheduleResponse[]; errorMessage: string | null; hasError: boolean } | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const requestKey = `${user?.id ?? ''}:${reloadKey}`
  const schedules = scheduleResult?.key === requestKey ? scheduleResult.schedules : EMPTY_SCHEDULES
  const error = scheduleResult?.key === requestKey && scheduleResult.hasError
    ? (scheduleResult.errorMessage ?? text('تعذر تحميل جداول الصيانة.', 'Could not load maintenance schedules.'))
    : null
  const isLoading = Boolean(user) && scheduleResult?.key !== requestKey

  useEffect(() => {
    return subscribeDomainEvents(['maintenance', 'devices'], () => {
      setReloadKey((key) => key + 1)
    })
  }, [])

  useEffect(() => {
    if (!user) return

    let isMounted = true

    async function loadSchedules() {
      try {
        const caller: MaintenanceCallerContext = {
          user_id: user!.id,
          full_name: user!.full_name,
          organization_id: user!.organization_id,
          hospital_id: user!.hospital_id,
          role: user!.role,
        }
        const pageSize = 100
        const firstPage = await maintenanceService.listSchedules(
          { page: 1, page_size: pageSize, include_inactive: true, sort: 'next_due_date', order: 'asc' },
          caller,
        )
        const pages = await Promise.all(
          Array.from({ length: Math.ceil(firstPage.total / pageSize) - 1 }, (_, index) =>
            maintenanceService.listSchedules(
              { page: index + 2, page_size: pageSize, include_inactive: true, sort: 'next_due_date', order: 'asc' },
              caller,
            ),
          ),
        )

        if (isMounted) setScheduleResult({ key: requestKey, schedules: [...firstPage.items, ...pages.flatMap((page) => page.items)], errorMessage: null, hasError: false })
      } catch (reason) {
        if (isMounted) {
          setScheduleResult({ key: requestKey, schedules: [], errorMessage: reason instanceof Error ? reason.message : null, hasError: true })
        }
      }
    }

    void loadSchedules()
    return () => { isMounted = false }
  }, [user, reloadKey, requestKey])

  function retryDashboardData() {
    setReloadKey((key) => key + 1)
  }

  const scheduleGroups = useMemo(() => {
    const today = getLocalDateString()
    const active = schedules.filter((schedule) => schedule.is_active)
    return {
      total: active.length,
      dueToday: active.filter((schedule) => schedule.next_due_date === today),
      overdue: active.filter((schedule) => schedule.next_due_date < today),
      upcoming: active.filter((schedule) => schedule.next_due_date > today),
    }
  }, [schedules])

  return (
    <div className="space-y-5 lg:space-y-6">
      <MaintenanceSummary
        total={scheduleGroups.total}
        dueToday={scheduleGroups.dueToday.length}
        overdue={scheduleGroups.overdue.length}
        upcoming={scheduleGroups.upcoming.length}
        isLoading={isLoading}
        error={error}
        onRetry={retryDashboardData}
      />
      <DueMaintenance schedules={scheduleGroups.dueToday} isLoading={isLoading} error={error} />
      <OverdueMaintenance schedules={scheduleGroups.overdue} isLoading={isLoading} error={error} />
      <UpcomingMaintenance schedules={scheduleGroups.upcoming.slice(0, 5)} isLoading={isLoading} error={error} />
      <RecentMaintenanceRecords reloadKey={reloadKey} onRetry={retryDashboardData} />
    </div>
  )
}

export default MaintenanceOverview
