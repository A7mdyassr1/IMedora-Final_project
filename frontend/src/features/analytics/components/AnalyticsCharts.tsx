import { BarChart3 } from 'lucide-react'

import type {
  AnalyticsChartDatum,
  AnalyticsPartConsumptionItem,
  AnalyticsTrendPoint,
} from '../../../types/analytics.types'
import { useLanguage } from '../../../locales/languageStore'

const FALLBACK_COLORS = ['#149978', '#173b50', '#5bd6c4', '#e6a23c', '#7795a5', '#0ea5e9']

function ChartEmptyState({ message }: { message: string }) {
  return (
    <div className="flex min-h-44 flex-col items-center justify-center rounded-xl bg-slate-50/80 px-4 py-8 text-center">
      <BarChart3 size={24} className="mb-2 text-slate-400" aria-hidden="true" />
      <p className="text-xs font-semibold text-slate-500">{message}</p>
    </div>
  )
}

export function DonutChartCard({
  title,
  subtitle,
  data,
  centerLabel,
  emptyMessage,
}: {
  title: string
  subtitle: string
  data: AnalyticsChartDatum[]
  centerLabel: string
  emptyMessage?: string
}) {
  const { text } = useLanguage()
  const resolvedEmptyMessage = emptyMessage ?? text('لا توجد بيانات متاحة للعرض في هذا النطاق.', 'No data available for this range.')
  const total = data.reduce((sum, item) => sum + item.value, 0)

  const segments = data.reduce<
    Array<AnalyticsChartDatum & { startPct: number; endPct: number; pct: number; fill: string }>
  >((acc, item, index) => {
    const prevEnd = acc.length > 0 ? acc[acc.length - 1].endPct : 0
    const pct = total > 0 ? (item.value / total) * 100 : 0
    acc.push({
      ...item,
      startPct: prevEnd,
      endPct: prevEnd + pct,
      pct,
      fill: item.color ?? FALLBACK_COLORS[index % FALLBACK_COLORS.length],
    })
    return acc
  }, [])

  const gradientStops =
    total > 0
      ? segments.map((s) => `${s.fill} ${s.startPct.toFixed(2)}% ${s.endPct.toFixed(2)}%`).join(', ')
      : '#e2e8f0 0% 100%'

  return (
    <article className="flex min-w-0 flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.025] sm:p-5">
      <div className="mb-4">
        <h3 className="text-base font-extrabold text-[#173b50]">{title}</h3>
        <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>
      </div>

      {total === 0 ? (
        <ChartEmptyState message={resolvedEmptyMessage} />
      ) : (
        <div className="flex flex-1 flex-col items-center justify-around gap-5 sm:flex-row">
          <div
            className="relative grid h-40 w-40 shrink-0 place-items-center rounded-full"
            style={{ background: `conic-gradient(${gradientStops})` }}
            role="img"
            aria-label={`${title}: ${text('إجمالي', 'Total')} ${total}`}
          >
            <div className="flex h-28 w-28 flex-col items-center justify-center rounded-full bg-white text-center shadow-inner">
              <strong className="text-2xl font-extrabold tabular-nums text-[#173b50]">
                {total}
              </strong>
              <span className="text-[11px] font-semibold text-slate-500">{centerLabel}</span>
            </div>
          </div>

          <ul className="w-full flex-1 space-y-2.5 sm:max-w-[230px]">
            {segments.map((item) => (
              <li key={item.key} className="flex items-center gap-2.5 text-xs">
                <span
                  className="h-3 w-3 shrink-0 rounded-full"
                  style={{ backgroundColor: item.fill }}
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1 truncate font-semibold text-slate-700">
                  {item.label}
                </span>
                <strong className="shrink-0 tabular-nums text-[#173b50]">{item.value}</strong>
                <span className="w-11 shrink-0 text-end tabular-nums text-[11px] text-slate-500">
                  {Math.round(item.pct)}%
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  )
}

export function HorizontalBarChartCard({
  title,
  subtitle,
  data,
  unitLabel = '',
  emptyMessage,
}: {
  title: string
  subtitle: string
  data: AnalyticsChartDatum[]
  unitLabel?: string
  emptyMessage?: string
}) {
  const { text } = useLanguage()
  const resolvedEmptyMessage = emptyMessage ?? text('لا توجد بيانات متاحة للعرض في هذا النطاق.', 'No data available for this range.')
  const total = data.reduce((sum, item) => sum + item.value, 0)
  const maxVal = data.reduce((max, item) => Math.max(max, item.value), 0)

  return (
    <article className="flex min-w-0 flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.025] sm:p-5">
      <div className="mb-4 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-base font-extrabold text-[#173b50]">{title}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>
        </div>
        {total > 0 && (
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold tabular-nums text-slate-600">
            {text('الإجمالي:', 'Total:')} {total}
          </span>
        )}
      </div>

      {total === 0 ? (
        <ChartEmptyState message={resolvedEmptyMessage} />
      ) : (
        <ul className="space-y-3">
          {data.map((item, index) => {
            const widthPct = maxVal > 0 ? Math.max(4, (item.value / maxVal) * 100) : 0
            const sharePct = total > 0 ? Math.round((item.value / total) * 100) : 0
            const fill = item.color ?? FALLBACK_COLORS[index % FALLBACK_COLORS.length]
            return (
              <li key={item.key} className="space-y-1">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate font-bold text-slate-700" title={item.label}>
                    {item.label}
                  </span>
                  <span className="shrink-0 tabular-nums font-bold text-[#173b50]">
                    {item.value}
                    {unitLabel ? ` ${unitLabel}` : ''}
                    <span className="ms-1.5 font-normal text-slate-500">({sharePct}%)</span>
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full transition-all"
                    style={{
                      width: `${item.value === 0 ? 0 : widthPct}%`,
                      backgroundColor: fill,
                    }}
                  />
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </article>
  )
}

export function TrendChartCard({
  title,
  subtitle,
  points,
  granularity,
}: {
  title: string
  subtitle: string
  points: AnalyticsTrendPoint[]
  granularity: 'day' | 'month'
}) {
  const { text } = useLanguage()
  const maxTotal = points.reduce((max, point) => Math.max(max, point.total), 0)
  const yMax = Math.max(4, Math.ceil(maxTotal * 1.15))

  const chartWidth = 540
  const chartHeight = 200
  const padLeft = 24
  const padRight = 36
  const padTop = 16
  const padBottom = 34
  const plotWidth = chartWidth - padLeft - padRight
  const plotHeight = chartHeight - padTop - padBottom

  const coords = points.map((point, index) => {
    const x =
      points.length === 1
        ? padLeft + plotWidth / 2
        : padLeft + (index / (points.length - 1)) * plotWidth
    const yTotal = padTop + plotHeight - (point.total / yMax) * plotHeight
    const yClosed = padTop + plotHeight - (point.closed_or_resolved / yMax) * plotHeight
    return { ...point, x, yTotal, yClosed }
  })

  const totalLinePath = coords
    .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.yTotal.toFixed(1)}`)
    .join(' ')

  const closedLinePath = coords
    .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.yClosed.toFixed(1)}`)
    .join(' ')

  const areaPath =
    coords.length > 0
      ? `${totalLinePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(padTop + plotHeight).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(padTop + plotHeight).toFixed(1)} Z`
      : ''

  const gridTicks = [0, 0.25, 0.5, 0.75, 1]

  return (
    <article className="flex min-w-0 flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.025] sm:p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-base font-extrabold text-[#173b50]">{title}</h3>
          <p className="mt-0.5 text-xs text-slate-500">
            {subtitle} ({granularity === 'day' ? text('تجميع يومي', 'Daily breakdown') : text('تجميع شهري', 'Monthly breakdown')})
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] font-bold">
          <span className="inline-flex items-center gap-1.5 text-[#173b50]">
            <span className="h-2.5 w-2.5 rounded-full bg-[#149978]" aria-hidden="true" />
            {text('إجمالي البلاغات', 'Total tickets')}
          </span>
          <span className="inline-flex items-center gap-1.5 text-slate-600">
            <span className="h-2.5 w-2.5 rounded-full bg-[#173b50]" aria-hidden="true" />
            {text('محلولة / مغلقة', 'Resolved / closed')}
          </span>
        </div>
      </div>

      {points.length === 0 ? (
        <ChartEmptyState message={text('لا توجد طلبات صيانة مسجلة ضمن النطاق الزمني المحدد.', 'No maintenance tickets recorded in the selected date range.')} />
      ) : (
        <div className="w-full overflow-x-auto" dir="ltr">
          <svg
            viewBox={`0 0 ${chartWidth} ${chartHeight}`}
            className="h-56 w-full min-w-[360px]"
            role="img"
            aria-label={title}
          >
            {gridTicks.map((ratio) => {
              const y = padTop + plotHeight - ratio * plotHeight
              const tickValue = Math.round(ratio * yMax)
              return (
                <g key={ratio}>
                  <line
                    x1={padLeft}
                    y1={y}
                    x2={chartWidth - padRight}
                    y2={y}
                    stroke="var(--chart-grid)"
                    strokeDasharray="3 3"
                  />
                  <text
                    x={chartWidth - padRight + 8}
                    y={y + 4}
                    fontSize="10"
                    fill="var(--chart-label)"
                    textAnchor="start"
                  >
                    {tickValue}
                  </text>
                </g>
              )
            })}

            {coords.length > 1 && (
              <>
                <path d={areaPath} fill="#149978" fillOpacity="0.09" />
                <path
                  d={totalLinePath}
                  fill="none"
                  stroke="#149978"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                <path
                  d={closedLinePath}
                  fill="none"
                  stroke="var(--chart-2)"
                  strokeWidth="2"
                  strokeDasharray="4 3"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </>
            )}

            {coords.map((point) => (
              <g key={point.period_key}>
                <circle cx={point.x} cy={point.yTotal} r="4.5" fill="#149978" stroke="var(--surface)" strokeWidth="1.5">
                  <title>{`${point.label}: ${point.total} ${text('إجمالي', 'total')} · ${point.closed_or_resolved} ${text('محلول/مغلق', 'resolved/closed')}`}</title>
                </circle>
                <circle cx={point.x} cy={point.yClosed} r="3.5" fill="var(--chart-2)" stroke="var(--surface)" strokeWidth="1.2">
                  <title>{`${point.label}: ${point.closed_or_resolved} ${text('محلول/مغلق', 'resolved/closed')}`}</title>
                </circle>
                <text
                  x={point.x}
                  y={point.yTotal - 8}
                  fontSize="10"
                  fontWeight="700"
                  fill="var(--chart-2)"
                  textAnchor="middle"
                >
                  {point.total}
                </text>
                <text
                  x={point.x}
                  y={chartHeight - 10}
                  fontSize="10"
                  fill="var(--chart-label)"
                  textAnchor="middle"
                >
                  {point.label}
                </text>
              </g>
            ))}
          </svg>
        </div>
      )}
    </article>
  )
}

export function PartsConsumptionCard({
  items,
  emptyMessage,
}: {
  items: AnalyticsPartConsumptionItem[]
  emptyMessage: string
}) {
  const { text } = useLanguage()
  const maxConsumed = items.reduce((max, item) => Math.max(max, item.consumed_quantity), 0)
  const totalConsumed = items.reduce((sum, item) => sum + item.consumed_quantity, 0)

  return (
    <article className="flex min-w-0 flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.025] sm:p-5">
      <div className="mb-4 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-base font-extrabold text-[#173b50]">{text('مؤشرات استهلاك قطع الغيار', 'Spare parts consumption metrics')}</h3>
          <p className="mt-0.5 text-xs text-slate-500">
            {text('الكميات المستهلكة في سجلات الصيانة مقارنة بالمخزون الحالي', 'Quantities consumed in maintenance records compared with current stock')}
          </p>
        </div>
        {totalConsumed > 0 && (
          <span className="rounded-full bg-teal-50 px-2.5 py-1 text-[11px] font-bold tabular-nums text-teal-900">
            {text('إجمالي الوحدات:', 'Total units:')} {totalConsumed}
          </span>
        )}
      </div>

      {items.length === 0 ? (
        <ChartEmptyState message={emptyMessage} />
      ) : (
        <ul className="space-y-3">
          {items.map((item) => {
            const widthPct = maxConsumed > 0 ? Math.max(6, (item.consumed_quantity / maxConsumed) * 100) : 0
            return (
              <li key={item.part_id} className="space-y-1.5 rounded-xl border border-slate-100 bg-slate-50/70 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <span className="font-bold text-slate-800">{item.part_name}</span>
                    <span dir="ltr" className="ms-2 font-mono text-[11px] text-slate-500">
                      {item.part_number}
                    </span>
                  </div>
                  <div className="flex items-center gap-3 tabular-nums">
                    <span className="font-extrabold text-[#149978]">
                      {text('مستهلك:', 'Consumed:')} {item.consumed_quantity}
                    </span>
                    {item.current_stock !== null && (
                      <span className="text-slate-500">{text('المتوفر:', 'In stock:')} {item.current_stock}</span>
                    )}
                  </div>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200/80">
                  <div
                    className="h-full rounded-full bg-[#149978]"
                    style={{ width: `${widthPct}%` }}
                  />
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </article>
  )
}
