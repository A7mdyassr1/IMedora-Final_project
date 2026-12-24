
import MaintenanceOverview from "../components/MaintenanceOverview"
import PageHeader from "../../../../components/layout/PageHeader"
import { CalendarDays, ListChecks } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../../auth/context/AuthContext'
import { canReadMaintenance } from '../../../../utils/maintenancePermissions'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection } from '../../../../locales/direction.utils'

function MaintenanceDashboardPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)

  if (!user || !canReadMaintenance(user.role)) {
    return <main dir={direction} className="mx-auto max-w-[1600px] rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">{text('لا تملك صلاحية الاطلاع على بيانات الصيانة.', 'You do not have permission to view maintenance data.')}</main>
  }

  return (
    <main
      dir={direction}
      className="mx-auto min-h-full w-full max-w-[1600px] space-y-6 pb-10 text-slate-800"
    >
      <PageHeader
        section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')}
        current={text('الصيانة', 'Maintenance')}
        title={text('إدارة الصيانة', 'Maintenance management')}
        description={text('متابعة مواعيد الصيانة الدورية وسجلات الصيانة وحالة الأجهزة.', 'Track preventive maintenance schedules, service records, and device status.')}
        actions={(
          <div className="flex flex-wrap gap-2">
            <Link
              to="/maintenance/schedules"
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#149978] px-4 text-sm font-semibold text-white transition hover:bg-[#117d64] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978] focus-visible:ring-offset-2"
            >
              <CalendarDays size={17} aria-hidden="true" />
              {text('إنشاء جدول صيانة', 'Create maintenance schedule')}
            </Link>
            <Link
              to="/maintenance/schedules"
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[#cdeee8] bg-[#e8f8f6] px-4 text-sm font-semibold text-[#173b50] transition hover:bg-[#d8f2ed] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978] focus-visible:ring-offset-2"
            >
              <ListChecks size={17} aria-hidden="true" />
              {text('عرض كل الجداول', 'View all schedules')}
            </Link>
          </div>
        )}
      />

      <section aria-label={text('نظرة عامة على الصيانة', 'Maintenance overview')}>
        <MaintenanceOverview />
      </section>
    </main>
  )
}

export default MaintenanceDashboardPage
