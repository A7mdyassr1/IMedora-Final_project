import { AlertTriangle, ArrowLeft, ArrowRight, CalendarCheck2, CalendarClock, ClipboardList } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection } from '../../../../locales/direction.utils'

interface MaintenanceSummaryProps {
  total: number
  dueToday: number
  overdue: number
  upcoming: number
  isLoading: boolean
  error: string | null
  onRetry: () => void
}

function MaintenanceSummary({ total, dueToday, overdue, upcoming, isLoading, error, onRetry }: MaintenanceSummaryProps) {
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const ForwardArrow = language === 'ar' ? ArrowLeft : ArrowRight

  const cards = [
    {
      title: text('إجمالي الجداول النشطة', 'Total active schedules'),
      description: text('جداول الصيانة المفعّلة', 'Enabled maintenance schedules'),
      value: total,
      icon: ClipboardList,
      tone: 'border-[#cdeee8] bg-[#e8f8f6]',
      iconTone: 'bg-white text-[#149978]',
      valueTone: 'text-[#173b50]',
    },
    {
      title: text('مستحق اليوم', 'Due today'),
      description: text('يحين موعدها اليوم', 'Scheduled for today'),
      value: dueToday,
      icon: CalendarCheck2,
      tone: 'border-amber-200 bg-amber-50/70',
      iconTone: 'bg-amber-100 text-amber-700',
      valueTone: 'text-amber-800',
    },
    {
      title: text('متأخر', 'Overdue'),
      description: text('تجاوزت تاريخ الاستحقاق', 'Past due date'),
      value: overdue,
      icon: AlertTriangle,
      tone: 'border-rose-200 bg-rose-50/70',
      iconTone: 'bg-rose-100 text-rose-700',
      valueTone: 'text-rose-800',
    },
    {
      title: text('الصيانة القادمة', 'Upcoming maintenance'),
      description: text('موعدها بعد اليوم', 'Due after today'),
      value: upcoming,
      icon: CalendarClock,
      tone: 'border-sky-200 bg-sky-50/70',
      iconTone: 'bg-sky-100 text-sky-700',
      valueTone: 'text-sky-800',
    },
  ]

  return (
    <section className="space-y-3" dir={direction} aria-labelledby="maintenance-summary-title">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-bold text-[#149978]">{text('نظرة سريعة', 'Quick overview')}</p>
          <h2 id="maintenance-summary-title" className="mt-1 text-xl font-bold tracking-tight text-[#173b50]">{text('ملخص الصيانة', 'Maintenance summary')}</h2>
          <p className="mt-1 text-sm text-slate-500">{text('مواعيد الجداول النشطة محسوبة حسب تاريخ اليوم المحلي.', 'Active schedule dates calculated against today’s local date.')}</p>
        </div>
        <Link to="/maintenance/schedules" className="inline-flex h-9 items-center gap-2 rounded-lg border border-[#cdeee8] bg-white px-3 text-sm font-semibold text-[#173b50] transition hover:bg-[#e8f8f6] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978] focus-visible:ring-offset-2">
          {text('إدارة الجداول', 'Manage schedules')}
          <ForwardArrow size={15} aria-hidden="true" />
        </Link>
      </div>

      {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{text('تعذر تحميل مؤشرات الصيانة حاليًا.', 'Could not load maintenance metrics right now.')}</p>}

      {error && <button type="button" onClick={onRetry} className="rounded-md px-2 py-1 text-sm font-semibold text-rose-800 underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-600">{text('إعادة المحاولة', 'Retry')}</button>}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((card) => (
          <article key={card.title} className={`min-h-[116px] rounded-xl border p-4 sm:p-5 ${card.tone}`}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-700">{card.title}</h3>
                <p className="mt-1 text-xs text-slate-500">{card.description}</p>
              </div>
              <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg ${card.iconTone}`}>
                <card.icon size={18} strokeWidth={1.8} aria-hidden="true" />
              </span>
            </div>
            <p className={`mt-3 text-3xl font-bold tabular-nums ${card.valueTone}`}>
              {isLoading || error ? '—' : card.value}
            </p>
          </article>
        ))}
      </div>
    </section>
  )
}

export default MaintenanceSummary
