
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  Monitor,
  CheckCircle2,
  Wrench,
  CircleAlert,
  CalendarDays,
  ClipboardList,
  HeartPulse,
  ScanLine,
  Siren,
} from 'lucide-react'
import { useAuth } from '../../features/auth/context/AuthContext'
import { useDashboard } from '../../features/dashboard/hooks/useDashboard'
import EndingSoonCard from '../../features/contracts/components/EndingSoonCard'
import { canReadMaintenance } from '../../utils/maintenancePermissions'
import { useLanguage } from '../../locales/languageStore'
import {
  displayDepartmentName,
  displayDemoTicketText,
  displayDemoPersonName,
  displayDeviceName,
  displayMaintenanceType,
  displayTicketPriority,
  displayTicketStatus,
} from '../../locales/displayLabels'

function DashboardPage() {
  const { language, t } = useLanguage()
  const { user } = useAuth()
  const { data, isLoading, error, retry } = useDashboard()
  const dashboardStats = data?.stats
  const canReadOperational = Boolean(user && canReadMaintenance(user.role))
  const criticalRiskCount = dashboardStats ? dashboardStats.criticalRisks : '—'
  const recentMaintenance = data?.recentMaintenance ?? []
  const recentTickets = data?.recentTickets ?? []

const firstName = user?.full_name?.trim().split(/\s+/)[0] || ''

const messages = [t('dashboardMessage1'), t('dashboardMessage2'), t('dashboardMessage3'), t('dashboardMessage4'), t('dashboardMessage5'), t('dashboardMessage6'), t('dashboardMessage7')]

const [currentDate] = useState(() => new Date())

const dayNumber = Math.floor(
  new Date(
    currentDate.getFullYear(),
    currentDate.getMonth(),
    currentDate.getDate()
  ).getTime() / 86400000
)

const dailyMessage =
  messages[((dayNumber % messages.length) + messages.length) % messages.length]

const hour = currentDate.getHours()

const greeting =
  hour >= 5 && hour < 12
    ? t('dashboardGreetingMorning')
    : hour >= 12 && hour < 18
      ? t('dashboardGreetingEvening')
      : t('dashboardGreetingNight')

  const total = dashboardStats?.totalDevices ?? 0

  const getPercentage = (value: number) => {
    const percentage =
      dashboardStats && total > 0 ? (value / total) * 100 : 0
    return Number.isFinite(percentage) ? percentage : 0
  }

  const operationalPercentage = getPercentage(
    dashboardStats?.operationalDevices ?? 0,
  )
  const maintenancePercentage = getPercentage(
    dashboardStats?.maintenanceDevices ?? 0,
  )
  const outPercentage = getPercentage(
    dashboardStats?.outOfServiceDevices ?? 0,
  )

  const today = currentDate.toLocaleDateString(language === 'ar' ? 'ar-EG' : 'en-US', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  })

  return (
    <main
      dir={language === 'ar' ? 'rtl' : 'ltr'}
      className="flex w-full min-w-0 flex-col gap-4 pb-8 sm:gap-6 text-[#193B4D]"
    >
{/* PERSONAL WELCOME */}
<section
  dir={language === 'ar' ? 'rtl' : 'ltr'}
  className="relative flex min-h-[120px] items-center justify-between gap-3 px-4 py-4 sm:min-h-[155px] sm:px-6 sm:py-5 overflow-hidden rounded-2xl bg-gradient-to-l from-[#176B66] to-[#214E5B] text-white shadow-sm"
>
  <div className="relative z-10 min-w-0 flex-1">
    <div className="mb-2 flex items-center gap-2 text-[11px] text-white sm:mb-3 sm:text-xs">
      <CalendarDays size={16} />
      <span>{today}</span>
    </div>

    <h1 className="text-base font-bold leading-snug sm:text-xl md:text-2xl">
      {firstName ? `${greeting}${language === 'ar' ? '، ' : ', '}${displayDemoPersonName(firstName, language)}` : `${greeting}`}
    </h1>

    <p className="mt-1 text-xs leading-relaxed text-white sm:mt-2 sm:text-sm">
      {dailyMessage}
    </p>

    <p className="mt-2 hidden text-xs text-white sm:block">
      {t('dashboardWish')}
    </p>
  </div>

  <div className="relative z-10 flex shrink-0 items-center gap-2 sm:gap-3">
    {user?.avatar_url ? (
      <img
        src={user.avatar_url}
        alt={user.full_name}
        className="h-11 w-11 rounded-full sm:h-14 sm:w-14 border-2 border-white/70 object-cover"
      />
    ) : (
      <div className="flex h-11 w-11 items-center justify-center rounded-full sm:h-14 sm:w-14 border-2 border-white/50 bg-white/15 text-xl font-bold">
        {displayDemoPersonName(firstName, language).charAt(0)}
      </div>
    )}

  </div>

  <div className="pointer-events-none absolute -left-12 -top-16 h-48 w-48 rounded-full border border-white/10" />
</section>


      {/* SECTION TITLE */}
      <section className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="mt-1 text-xl font-extrabold text-[#193B4D]">
            {t('overview')}
          </h2>
          <p className="mt-1 text-xs text-slate-400">
            {t('dashboardSummary')}
          </p>
        </div>

        <div className="flex items-center gap-2 rounded-xl border border-[#DCEFE9] bg-[#EFF9F5] px-4 py-2.5 text-xs font-bold text-[#0e7560]">
          <Monitor size={18} />
          {dashboardStats ? total : '—'} {t('registeredDeviceCount')}
        </div>
      </section>

      {(isLoading || error) && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#DCEFE9] bg-white px-4 py-3 text-xs text-slate-500"
          role={error ? 'alert' : 'status'}
        >
          <span>{error ? t('loadDashboardError') : t('loadingDashboard')}</span>
          {error && (
            <button type="button" onClick={retry} className="font-bold text-[#0e7560] underline">
              {t('retry')}
            </button>
          )}
        </div>
      )}

      {/* STATS */}
<section className="motion-stagger grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <article className="relative min-h-[140px] overflow-hidden rounded-2xl sm:min-h-[170px] bg-gradient-to-br from-[#167F75] to-[#105B61] p-4 text-white shadow-sm transition duration-300 hover:-translate-y-0.5 hover:shadow-lg">
          <div className="absolute -left-5 -top-7 h-28 w-28 rounded-full bg-white/5" />
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold leading-snug sm:text-xs text-white">
              {t('totalDevices')}
            </span>
            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-white/15">
              <Monitor size={20} />
            </div>
          </div>

          <strong className="mt-5 block text-[26px] font-extrabold sm:text-[38px]">
            {dashboardStats?.totalDevices ?? '—'}
          </strong>

          <div className="mt-3 flex items-center justify-between text-[11px] text-white">
            <span>{t('registeredDevices')}</span>
            <ScanLine size={24} className="opacity-70" aria-hidden="true" />
          </div>
        </article>

        <article className="relative min-h-[140px] overflow-hidden rounded-2xl border border-[#D9EEE3] bg-gradient-to-br from-[#F1FBF5] to-[#DDF3E7] p-4 text-[#176D57] transition duration-300 hover:-translate-y-0.5 hover:shadow-lg sm:min-h-[170px]">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold leading-snug sm:text-xs">
              {t('operational')}
            </span>
            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-white/80">
              <CheckCircle2 size={20} />
            </div>
          </div>

          <strong className="mt-5 block text-[26px] font-extrabold sm:text-[38px]">
            {dashboardStats?.operationalDevices ?? '—'}
          </strong>

          <div className="mt-4 flex items-center justify-between text-[11px]">
            <span className="text-[#3f6f5b]">{t('fromTotal')}</span>
            <strong>{dashboardStats ? `${operationalPercentage.toFixed(1)}%` : '—'}</strong>
          </div>

          <div className="mt-2 h-[6px] overflow-hidden rounded-full bg-[#B8DFCA]">
            <div
              className="h-full rounded-full bg-[#159B79]"
              style={{ width: `${operationalPercentage}%` }}
            />
          </div>
        </article>

        <article className="relative min-h-[140px] overflow-hidden rounded-2xl sm:min-h-[170px] border border-[#F0E3C4] bg-gradient-to-br from-[#FFF9E9] to-[#F8EAC9] p-4 text-[#7d530d] transition duration-300 hover:-translate-y-0.5 hover:shadow-lg">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold leading-snug sm:text-xs">
              {t('maintenanceNeeded')}
            </span>
            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-white/80">
              <Wrench size={20} />
            </div>
          </div>

          <strong className="mt-5 block text-[26px] font-extrabold sm:text-[38px]">
            {dashboardStats?.maintenanceDevices ?? '—'}
          </strong>

          <div className="mt-4 flex items-center justify-between text-[11px] text-[#76591c]">
            <span>{t('needsTechnician')}</span>
            <Activity size={24} className="opacity-70" aria-hidden="true" />
          </div>
        </article>

        <article className="relative min-h-[140px] overflow-hidden rounded-2xl border border-[#F0DADA] bg-gradient-to-br from-[#FFF4F2] to-[#F8DFDF] p-4 text-[#a13f45] transition duration-300 hover:-translate-y-0.5 hover:shadow-lg sm:min-h-[170px]">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold leading-snug sm:text-xs">
              {t('outOfService')}
            </span>
            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-white/80">
              <CircleAlert size={20} />
            </div>
          </div>

          <strong className="mt-5 block text-[26px] font-extrabold sm:text-[38px]">
            {dashboardStats?.outOfServiceDevices ?? '—'}
          </strong>

          <div className="mt-4 flex items-center justify-between text-[11px] text-[#96434a]">
            <span>{t('unavailable')}</span>
            <Siren size={24} className="opacity-70" aria-hidden="true" />
          </div>
        </article>
      </section>

      {/* ANALYTICS */}
      <section className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-[1.35fr_1fr]">

        {/* DONUT CHART */}
        <article className="overflow-hidden rounded-2xl border border-[#E9EFF0] bg-white p-4 shadow-[0_5px_20px_rgba(23,59,80,0.035)] md:p-6">
          <div className="flex items-start justify-between">
            <div>
              <h3 className="mt-1 text-base font-extrabold text-[#193B4D]">
                {t('deviceStatus')}
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                {t('statusDistribution')}
              </p>
            </div>

            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-[#E7F6F0] text-[#0e7560]">
              <Activity size={20} />
            </div>
          </div>

          <div className="mt-5 flex flex-col items-center justify-around gap-5 sm:mt-7 sm:flex-row sm:gap-8">
            <div
              className="relative grid h-[160px] w-[160px] shrink-0 sm:h-[190px] sm:w-[190px] place-items-center rounded-full"
              style={{
                background:
                  dashboardStats && total > 0
                    ? `conic-gradient(
                        #159B79 0% ${operationalPercentage}%,
                        #F0B94C ${operationalPercentage}% ${operationalPercentage + maintenancePercentage}%,
                        #E87979 ${operationalPercentage + maintenancePercentage}% 100%
                      )`
                    : '#E9EFF0',
              }}
            >
              <div className="flex h-[118px] w-[118px] sm:h-[140px] sm:w-[140px] flex-col items-center justify-center rounded-full bg-white">
                <strong className="text-[34px] font-extrabold text-[#193B4D]">
                  {dashboardStats ? total : '—'}
                </strong>
                <span className="mt-1 text-[11px] text-slate-400">
                  {t('totalDevices')}
                </span>
              </div>
            </div>

            <div className="flex w-full flex-col gap-3 sm:max-w-[220px]">
              <div className="flex items-center gap-3">
                <span className="h-3 w-3 shrink-0 rounded-full bg-[#159B79]" />
                <div className="flex-1">
                  <div className="flex justify-between gap-2 text-xs">
                    <span className="text-slate-500">{t('workingWell')}</span>
                    <strong className="text-[#193B4D]">
                      {dashboardStats?.operationalDevices ?? '—'}
                    </strong>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {dashboardStats ? `${operationalPercentage.toFixed(1)}%` : '—'} {t('total')}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <span className="h-3 w-3 shrink-0 rounded-full bg-[#F0B94C]" />
                <div className="flex-1">
                  <div className="flex justify-between gap-2 text-xs">
                    <span className="text-slate-500">{t('needsMaintenance')}</span>
                    <strong className="text-[#193B4D]">
                      {dashboardStats?.maintenanceDevices ?? '—'}
                    </strong>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {dashboardStats ? `${maintenancePercentage.toFixed(1)}%` : '—'} {t('total')}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <span className="h-3 w-3 shrink-0 rounded-full bg-[#E87979]" />
                <div className="flex-1">
                  <div className="flex justify-between gap-2 text-xs">
                    <span className="text-slate-500">{t('outOfService')}</span>
                    <strong className="text-[#193B4D]">
                      {dashboardStats?.outOfServiceDevices ?? '—'}
                    </strong>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {dashboardStats ? `${outPercentage.toFixed(1)}%` : '—'} {t('total')}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </article>

{/* OPERATIONAL FOLLOW-UP */}
<article className="min-w-0 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">

  <div className="mb-5">
    <h3 className="text-base font-bold text-[#193B4D]">
      {t('needsAttention')}
    </h3>
    <p className="mt-1 text-xs text-slate-500">
      {t('attentionSummary')}
    </p>
  </div>

  <div className="flex flex-col">

    <div className="flex items-start gap-2 border-b border-slate-100 py-4 sm:items-center sm:gap-3">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#FCEBE9] text-[#a5383e]">
        <ClipboardList size={18} />
      </div>

      <div className="min-w-0 flex-1">
        <h4 className="text-sm font-bold text-[#193B4D]">
          {t('openTickets')}
        </h4>
        <p className="mt-1 text-xs text-slate-500">
          {t('ticketsNotClosed')}
        </p>
      </div>

      <strong className="shrink-0 text-lg font-bold text-[#a5383e] sm:text-xl">
        {dashboardStats?.openTickets ?? '—'}
      </strong>
    </div>

    <div className="flex items-start gap-2 border-b border-slate-100 py-4 sm:items-center sm:gap-3">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#FFF4E2] text-[#855507]">
        <CircleAlert size={18} />
      </div>

      <div className="min-w-0 flex-1">
        <h4 className="text-sm font-bold text-[#193B4D]">
        {t('criticalRiskDevices')}
        </h4>
        <p className="mt-1 text-xs text-slate-500">
          {t('currentRisk')}
        </p>
      </div>

      <strong className="shrink-0 text-lg font-bold text-[#855507] sm:text-xl">
        {canReadOperational ? criticalRiskCount : '—'}
      </strong>
    </div>

    <div className="flex items-start gap-2 py-4 sm:items-center sm:gap-3">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#EAF3FC] text-[#3a6096]">
        <Wrench size={18} />
      </div>

      <div className="min-w-0 flex-1">
        <h4 className="text-sm font-bold text-[#193B4D]">
          {t('maintenanceDue')}
        </h4>
        <p className="mt-1 text-xs text-slate-500">
          {t('activeOverdueSchedules')}
        </p>
      </div>

      <strong className="shrink-0 text-lg font-bold text-[#3a6096] sm:text-xl">
        {canReadOperational ? (dashboardStats?.pendingMaintenance ?? '—') : '—'}
      </strong>
    </div>

  </div>
</article>

      </section>

      {/* RECENT ACTIVITY */}
      <section className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-2">

        {/* MAINTENANCE */}
        <article className="min-w-0 overflow-hidden rounded-2xl border border-[#E9EFF0] bg-white p-4 shadow-[0_5px_20px_rgba(23,59,80,0.035)] md:p-6">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h3 className="mt-1 text-base font-extrabold text-[#193B4D]">
                {t('recentMaintenance')}
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                {t('recentOperations')}
              </p>
            </div>

            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-[#E7F6F0] text-[#0e7560]">
              <Wrench size={20} />
            </div>
          </div>

          <div className="mt-5 divide-y divide-slate-100">
            {recentMaintenance.length === 0 ? (
              <p className="py-4 text-xs text-slate-400" role="status">
                {error
                  ? t('maintenanceLoadError')
                  : isLoading
                    ? t('maintenanceLoading')
                    : t('noRecentMaintenance')}
              </p>
            ) : recentMaintenance.map((item) => (
              <div
                key={item.id}
                className="flex items-start gap-2 py-4 sm:items-center sm:gap-3"
              >
                <div className="grid h-9 w-9 sm:h-11 sm:w-11 shrink-0 place-items-center rounded-[15px] bg-[#EDF7F3] text-[#0e7560]">
                  <Monitor size={20} />
                </div>

                <div className="min-w-0 flex-1">
                  <strong className="block truncate text-xs font-bold text-[#193B4D]">
                    {displayDeviceName(item.deviceName, language)}
                  </strong>
                  <span className="mt-1 block text-[11px] text-slate-400">
                    {item.deviceCode} · {displayDepartmentName(item.department, language)}
                  </span>
                  <span className="mt-1 block text-[11px] text-slate-400">
                    {displayMaintenanceType(item.maintenanceType, language)} · {item.date}
                  </span>
                </div>

                <span
                  className={`shrink-0 rounded-full px-2 py-1 text-[11px] sm:px-2.5 sm:py-1.5 font-bold ${
                    item.status === 'مكتملة'
                      ? 'bg-[#E4F5EB] text-[#176D57]'
                      : item.status === 'قيد التنفيذ'
                        ? 'bg-[#FFF2D9] text-[#855507]'
                        : 'bg-[#EAF1FC] text-[#3a6096]'
                  }`}
                >
                  {language === 'ar'
                    ? item.status
                    : item.status === 'مكتملة'
                      ? t('completed')
                      : item.status === 'قيد التنفيذ'
                        ? t('inProgress')
                        : item.status === 'مجدولة'
                          ? 'Scheduled'
                          : item.status}
                </span>
              </div>
            ))}
          </div>
        </article>

        {/* TICKETS */}
        <article className="min-w-0 overflow-hidden rounded-2xl border border-[#E9EFF0] bg-white p-4 shadow-[0_5px_20px_rgba(23,59,80,0.035)] md:p-6">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h3 className="mt-1 text-base font-extrabold text-[#193B4D]">
                {t('ticketsTitle')}
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                {t('recentTickets')}
              </p>
            </div>

            <div className="grid h-9 w-9 sm:h-11 sm:w-11 place-items-center rounded-2xl bg-[#EAF3FC] text-[#3a6096]">
              <ClipboardList size={20} />
            </div>
          </div>

          <div className="mt-5 divide-y divide-slate-100">
            {recentTickets.length === 0 ? (
              <p className="py-4 text-xs text-slate-400" role="status">
                {error
                  ? t('ticketsLoadError')
                  : isLoading
                    ? t('ticketsLoading')
                    : t('noRecentTickets')}
              </p>
            ) : recentTickets.map((ticket) => (
              <Link
                key={ticket.id}
                to={`/tickets/${encodeURIComponent(ticket.id)}`}
                className="flex items-start justify-between gap-2 py-4 transition hover:bg-slate-50/70 sm:items-center sm:gap-3"
              >
                <div className="flex min-w-0 items-start gap-3">
                  <div className="mt-1 grid h-10 w-10 shrink-0 place-items-center rounded-[14px] bg-[#F0F4FA] text-[#3a6096]">
                    <ClipboardList size={18} />
                  </div>

                  <div className="min-w-0">
                    <span className="block text-[11px] font-bold text-[#3a6096]">
                      {ticket.number}
                    </span>
                    <strong className="mt-1 block truncate text-xs font-bold text-[#193B4D]">
                      {displayDemoTicketText(ticket.title, language)}
                    </strong>
                    <span className="mt-1 block text-[11px] text-slate-400">
                      {displayDemoTicketText(ticket.department, language)}
                    </span>
                  </div>
                </div>

                <div className="flex shrink-0 flex-col items-end gap-2">
                  <span
                    className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${
                      ticket.priority === 'حرجة' || ticket.priority === 'مرتفعة' || ticket.priority === 'عالية'
                        ? 'bg-[#FCE9E8] text-[#a5383e]'
                        : ticket.priority === 'متوسطة'
                          ? 'bg-[#FFF3DF] text-[#855507]'
                          : 'bg-[#EAF3FC] text-[#3a6096]'
                    }`}
                  >
                    {displayTicketPriority(ticket.priority, language)}
                  </span>

                  <span className="text-[11px] text-slate-400">
                    {displayTicketStatus(ticket.status, language)}
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </article>
      </section>

      {/* FOOTER */}
      <div className="flex min-w-0 flex-wrap items-center justify-center gap-2 rounded-2xl bg-[#F0F7F5] px-4 py-3 text-center text-[11px] text-[#47695f]">
        <HeartPulse size={16} />
        {t('dashboardAutoUpdated')}
      </div>
      {canReadOperational && <EndingSoonCard />}
    </main>
  )
}

export default DashboardPage
