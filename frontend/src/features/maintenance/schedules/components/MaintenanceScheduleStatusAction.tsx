import { LoaderCircle, Pause, Play } from 'lucide-react'

import type { MaintenanceScheduleResponse } from '../../../../types/maintenance.types'
import { useLanguage } from '../../../../locales/languageStore'

interface MaintenanceScheduleStatusActionProps {
  schedule: MaintenanceScheduleResponse
  pending: boolean
  onToggle: () => void
}

function MaintenanceScheduleStatusAction({ schedule, pending, onToggle }: MaintenanceScheduleStatusActionProps) {
  const { t } = useLanguage()
  const actionLabel = schedule.is_active ? t('pauseSchedule') : t('activateSchedule')

  return (
    <button
      type="button"
      onClick={onToggle}
      disabled={pending}
      aria-label={actionLabel}
      className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-600 transition hover:border-slate-300 hover:bg-slate-50 disabled:cursor-wait disabled:opacity-70"
    >
      {pending ? (
        <LoaderCircle size={14} className="animate-spin" aria-hidden="true" />
      ) : schedule.is_active ? (
        <Pause size={14} aria-hidden="true" />
      ) : (
        <Play size={14} aria-hidden="true" />
      )}
      {pending ? t('updating') : schedule.is_active ? t('pause') : t('activate')}
    </button>
  )
}

export default MaintenanceScheduleStatusAction
